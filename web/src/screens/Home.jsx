import { useCallback, useEffect, useState } from "react";
import {
  Area,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api, egp, egpNumber, entryWhen, fromEgp, openTrace } from "../lib.js";
import {
  Badge,
  CategoryPath,
  Button,
  EmptyState,
  Field,
  Icon,
  Input,
  Money,
  Panel,
  Section,
  Select,
  Sheet,
  Skeleton,
} from "../ui.jsx";

export function Home({ onNavigate, onOpenEntry, onMetaLoaded }) {
  const { t, tr } = useLanguage();
  const [data, setData] = useState(null);
  const [dash, setDash] = useState(null);
  const [goals, setGoals] = useState([]);
  const [editing, setEditing] = useState(null);

  const load = useCallback(() => {
    Promise.all([
      api("home"),
      api("planner").catch(() => ({ goals: [] })),
      api("dashboard").catch(() => null),
    ])
      .then(([homeData, plannerData, dashData]) => {
        setData(homeData);
        setGoals(plannerData.goals || []);
        setDash(dashData);
        onMetaLoaded?.(homeData);
      })
      .catch(() => {});
  }, [onMetaLoaded]);

  useEffect(() => {
    load();
    const handler = () => load();
    window.addEventListener("falousi:data-changed", handler);
    return () => window.removeEventListener("falousi:data-changed", handler);
  }, [load]);

  if (!data) {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-5 space-y-4">
          <Panel><Skeleton rows={4} /></Panel>
          <Panel><Skeleton rows={3} /></Panel>
        </div>
        <div className="lg:col-span-7 space-y-4">
          <Panel><Skeleton rows={2} /></Panel>
          <Panel><Skeleton rows={5} /></Panel>
        </div>
      </div>
    );
  }

  const percent = data.budget_pt
    ? Math.min(100, Math.round((data.used_pt / data.budget_pt) * 100))
    : 0;
  const over = data.remaining_pt < 0;
  const pool = data.mode === "income";
  const iu = t.incomeUi;
  const paceOver = data.guidance?.status === "over" || over;
  const totalLiquidPt = (data.accounts || []).reduce(
    (sum, acc) => sum + (acc.balance_pt || 0),
    0
  );
  const recentFive = (data.recent || []).slice(0, 5);
  // The burn chart compares against the calendar month's number, which the pool doesn't use.
  const miniTrack = pool ? [] : (dash?.on_track || []).map((r) => ({
    day: `D${r.day}`,
    actual: egpNumber(r.actual_pt),
    budget: egpNumber(r.budget_pt),
  }));
  const topCats = (dash?.categories || []).slice(0, 4);
  const totalCatPt = Math.max(
    1,
    topCats.reduce((s, c) => s + (c.used_pt || 0), 0)
  );
  const catColors = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)"];

  return (
    <div className="space-y-4">
      {data.insight && (
        <div className="bg-surface border border-line rounded-lg px-4 py-3 flex items-start justify-between gap-3">
          <div className="flex items-start gap-2.5 min-w-0">
            <span className="mt-0.5 w-6 h-6 rounded bg-brand-soft text-brand-ink inline-flex items-center justify-center shrink-0">
              <Icon name="sparkles" className="w-3.5 h-3.5" />
            </span>
            <div className="min-w-0">
              <div className="text-[13px] font-semibold text-ink">{t.insight}</div>
              <p className="text-[13px] text-muted mt-0.5 leading-relaxed">{tr(data.insight)}</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {onNavigate && (
              <Button variant="ghost" size="xs" onClick={() => onNavigate("charts")}>
                {t.nav.charts}
              </Button>
            )}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Left column: Free-to-Spend Position + Live Burn Curve + Active Goals */}
        <div className="lg:col-span-5 flex flex-col gap-4">
          <Panel className="flex flex-col justify-between gap-4">
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-medium text-muted">{pool ? iu.freeLeft : t.freeLeft}</span>
                <div className="flex items-center gap-1.5">
                  <Badge tone="neutral" className="num">
                    {pool ? iu.poolSince(data.pool_start) : data.month}
                  </Badge>
                  <Badge tone={over ? "stop" : paceOver ? "wait" : "brand"}>
                    {paceOver ? t.overPace : t.onPace}
                  </Badge>
                </div>
              </div>

              <div
                className={clsx(
                  "text-3xl md:text-[34px] font-bold tracking-tight leading-none",
                  over ? "text-stop" : "text-ink"
                )}
              >
                <Money pt={data.remaining_pt} animate />
              </div>

              <div className="space-y-1.5">
                <div className="h-2.5 rounded-full bg-raised border border-rule overflow-hidden">
                  <div
                    className={clsx(
                      "h-full transition-[width] duration-300",
                      over ? "bg-stop" : paceOver ? "bg-wait" : "bg-brand"
                    )}
                    style={{ width: `${percent}%` }}
                  />
                </div>
                <div className="flex items-center justify-between text-[13px] text-muted num">
                  <span>
                    {(pool ? iu.usedOf : t.usedOf)(
                      `${egp(data.used_pt)} ${t.egp}`,
                      `${egp(data.budget_pt)} ${t.egp}`
                    )}
                  </span>
                  <span>{percent}%</span>
                </div>
              </div>

              {/* Embedded Mini Burn Trajectory Chart */}
              {miniTrack.length > 1 && (
                <div className="pt-2 border-t border-rule">
                  <div className="flex items-center justify-between text-xs text-muted mb-1">
                    <span>{t.actualCumulative} vs. {t.budgetPaceLine}</span>
                    {onNavigate && (
                      <button
                        type="button"
                        onClick={() => onNavigate("charts")}
                        className="text-brand font-medium hover:underline"
                      >
                        {t.nav.charts} →
                      </button>
                    )}
                  </div>
                  <div className="h-28 w-full" dir="ltr">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={miniTrack} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
                        <XAxis dataKey="day" hide />
                        <YAxis hide domain={["dataMin", "dataMax"]} />
                        <Tooltip
                          content={({ active, payload, label }) => {
                            if (!active || !payload?.length) return null;
                            return (
                              <div className="bg-surface border border-line rounded px-2 py-1 text-xs num">
                                {label}: {Number(payload[0]?.value || 0).toLocaleString("en-US")} {t.egp}
                              </div>
                            );
                          }}
                        />
                        <Area
                          type="monotone"
                          dataKey="actual"
                          fill="var(--chart-1)"
                          fillOpacity={0.16}
                          stroke="var(--chart-1)"
                          strokeWidth={2}
                          isAnimationActive={false}
                        />
                        <Line
                          type="linear"
                          dataKey="budget"
                          stroke="var(--chart-compare)"
                          strokeWidth={1.5}
                          strokeDasharray="3 3"
                          dot={false}
                          isAnimationActive={false}
                        />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}
            </div>

            {pool && data.unsplit_count > 0 && (
              <button
                type="button"
                onClick={() => onNavigate?.("planner")}
                className="pressable w-full text-start px-3 py-2 rounded-md bg-wait-soft border border-rule text-[13px] text-ink"
              >
                {iu.unsplitBanner(`${egp(data.unsplit_pt)} ${t.egp}`, data.unsplit_count)}
              </button>
            )}

            {pool && data.guidance && (
              <div className="pt-3 border-t border-line space-y-2.5">
                <div className="grid grid-cols-3 divide-x rtl:divide-x-reverse divide-line bg-raised border border-rule rounded-md">
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate">{iu.lasts}</div>
                    <div className="text-[13px] font-semibold text-ink mt-0.5 num">
                      {data.guidance.runway_days == null ? "—" : iu.lastsDays(data.guidance.runway_days)}
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate" title={iu.pace}>{iu.pace}</div>
                    <div className="text-[13px] font-semibold text-ink mt-0.5">
                      <Money pt={data.guidance.pace_per_day_pt} />
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate">{iu.until}</div>
                    <div className="text-[13px] font-semibold text-ink mt-0.5 num">{data.guidance.until || "—"}</div>
                  </div>
                </div>
                <p className="text-[13px] text-muted leading-relaxed">
                  {data.guidance.runway_days == null
                    ? iu.noPace
                    : iu.lastsLine(data.guidance.runway_days, `${egp(data.guidance.pace_per_day_pt)} ${t.egp}`)}
                </p>
              </div>
            )}

            {!pool && data.guidance && (
              <div className="pt-3 border-t border-line space-y-2.5">
                <div className="grid grid-cols-3 divide-x rtl:divide-x-reverse divide-line bg-raised border border-rule rounded-md">
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate">{t.safePerDayShort}</div>
                    <div className="text-[13px] font-semibold text-ink mt-0.5">
                      <Money pt={data.guidance.safe_per_day_pt} />
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate">{t.daysLeft}</div>
                    <div className="text-[13px] font-semibold text-ink mt-0.5 num">
                      {data.guidance.days_left}
                    </div>
                  </div>
                  <div className="p-2.5">
                    <div className="text-[13px] text-muted truncate">{t.projectedEnd}</div>
                    <div
                      className={clsx(
                        "text-[13px] font-semibold mt-0.5",
                        data.guidance.projected_pt > data.budget_pt ? "text-wait" : "text-ink"
                      )}
                    >
                      <Money pt={data.guidance.projected_pt} />
                    </div>
                  </div>
                </div>
                <p className="text-[13px] text-muted leading-relaxed">
                  {t.safePerDay(
                    `${egp(data.guidance.safe_per_day_pt)} ${t.egp}`,
                    data.guidance.days_left
                  )}
                </p>
              </div>
            )}
          </Panel>

          <Section
            title={t.goals}
            className="flex-1 flex flex-col justify-between"
            action={
              onNavigate && (
                <Button variant="ghost" size="xs" onClick={() => onNavigate("planner")}>
                  {t.nav.planner}
                </Button>
              )
            }
          >
            {goals.length === 0 ? (
              <EmptyState
                message={t.noGoals}
                action={
                  onNavigate && (
                    <Button variant="secondary" size="xs" onClick={() => onNavigate("planner")}>
                      <Icon name="plus" className="w-3.5 h-3.5" />
                      {t.addGoal}
                    </Button>
                  )
                }
              />
            ) : (
              <div className="space-y-3">
                {goals.slice(0, 3).map((goal) => {
                  const pct = goal.target_pt
                    ? Math.min(100, Math.round((goal.saved_pt / goal.target_pt) * 100))
                    : 0;
                  return (
                    <div
                      key={goal.id}
                      className="p-3 rounded-md bg-raised border border-rule space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2 text-[13px]">
                        <span className="font-semibold text-ink truncate">{tr(goal.name)}</span>
                        <span className="text-muted num shrink-0">
                          <Money pt={goal.saved_pt} showCurrency={false} /> /{" "}
                          <Money pt={goal.target_pt} />
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-surface border border-line overflow-hidden">
                        <div className="h-full bg-brand" style={{ width: `${pct}%` }} />
                      </div>
                      <div className="flex items-center justify-between text-[13px] text-faint num">
                        <span>
                          {t.monthlyNeed}: <Money pt={goal.monthly_needed_pt} />
                        </span>
                        <span>{pct}%</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Section>
        </div>

        {/* Right column: Accounts Strip + Category Mix + Recent Ledger Table */}
        <div className="lg:col-span-7 flex flex-col gap-4">
          <Section
            title={t.accounts}
            noPad
            action={
              <div className="flex items-center gap-2 text-[13px]">
                <span className="text-muted">{t.totalLiquid}:</span>
                <Money pt={totalLiquidPt} className="font-semibold text-ink" />
              </div>
            }
          >
            <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 divide-line">
              {(data.accounts || []).map((account, idx) => (
                <div
                  key={account.key}
                  className={clsx(
                    "p-3.5 flex flex-col justify-between gap-1 min-w-0",
                    idx > 0 && "sm:border-s sm:border-line"
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-medium text-muted truncate">
                      {tr(account.name)}
                    </span>
                    {account.is_default && (
                      <Badge tone="neutral">{t.defaultAccount}</Badge>
                    )}
                  </div>
                  <div className="text-base font-semibold text-ink">
                    <Money pt={account.balance_pt} />
                  </div>
                </div>
              ))}
            </div>

            {topCats.length > 0 && (
              <div className="px-4 py-3 border-t border-line bg-raised/50 space-y-2">
                <div className="h-2 rounded-full bg-surface border border-line overflow-hidden flex">
                  {topCats.map((c, idx) => (
                    <div
                      key={c.category}
                      style={{
                        width: `${Math.round(((c.used_pt || 0) / totalCatPt) * 100)}%`,
                        backgroundColor: catColors[idx % catColors.length],
                      }}
                      className="h-full"
                    />
                  ))}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                  {topCats.map((c, idx) => (
                    <span key={c.category} className="inline-flex items-center gap-1.5 num">
                      <span
                        className="w-2 h-2 rounded-full"
                        style={{ backgroundColor: catColors[idx % catColors.length] }}
                      />
                      <span className="text-ink font-medium">{tr(c.category)}</span>
                      <span>({Math.round(((c.used_pt || 0) / totalCatPt) * 100)}%)</span>
                    </span>
                  ))}
                </div>
              </div>
            )}
          </Section>

          <Section
            title={t.recentEntries}
            noPad
            className="flex-1 flex flex-col justify-between"
            action={
              <div className="flex items-center gap-1.5">
                {onOpenEntry && (
                  <Button variant="secondary" size="xs" onClick={onOpenEntry}>
                    <Icon name="plus" className="w-3.5 h-3.5" />
                    {t.newEntryTrigger}
                  </Button>
                )}
                {onNavigate && (
                  <Button variant="ghost" size="xs" onClick={() => onNavigate("entries")}>
                    {t.viewAllEntries}
                  </Button>
                )}
              </div>
            }
          >
            {recentFive.length === 0 ? (
              <div className="p-4">
                <EmptyState message={t.noEntries} />
              </div>
            ) : (
              <div className="divide-y divide-rule">
                {recentFive.map((entry) => (
                  <button
                    key={entry.id}
                    type="button"
                    onClick={() => setEditing(entry)}
                    className="w-full px-4 py-2.5 text-start flex items-center justify-between gap-3 hover-surface transition-colors"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-[13px] font-medium text-ink truncate">
                          {entry.note ? tr(entry.note) : t.kinds[entry.kind] || entry.kind}
                        </span>
                        {entry.category && (
                          <Badge tone="neutral"><CategoryPath path={entry.category} /></Badge>
                        )}
                        {entry.shares?.length > 0 && (
                          <Badge tone="brand">
                            +{entry.shares.length} {t.person}
                          </Badge>
                        )}
                      </div>
                      <div className="text-[13px] text-faint mt-0.5 flex items-center gap-2 num">
                        <span>{entryWhen(entry, t.loggedOn)}</span>
                        <span>·</span>
                        <span>{t.kinds[entry.kind] || entry.kind}</span>
                        {entry.account && (
                          <>
                            <span>·</span>
                            <span>{tr(entry.account)}</span>
                          </>
                        )}
                      </div>
                    </div>
                    <div className="text-end shrink-0">
                      <div
                        className={clsx(
                          "text-[13px] font-semibold",
                          entry.kind === "income" ? "text-brand" : "text-ink"
                        )}
                      >
                        <Money
                          pt={entry.my_share_pt}
                          signed={entry.kind === "income"}
                        />
                      </div>
                      {entry.my_share_pt !== entry.amount_pt && (
                        <div className="text-xs text-faint">
                          {t.totalAmount}: <Money pt={entry.amount_pt} />
                        </div>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </Section>
        </div>
      </div>

      <EditEntrySheet
        entry={editing}
        categories={data.categories || []}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          load();
        }}
      />
    </div>
  );
}

export function EditEntrySheet({ entry, categories = [], onClose, onSaved }) {
  const { t } = useLanguage();
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [category, setCategory] = useState("");
  const [kind, setKind] = useState("free");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!entry) return;
    setAmount(fromEgp(entry.amount_pt));
    setNote(entry.note || "");
    setCategory(entry.category || "");
    setKind(entry.kind || "free");
    setDate(entry.date || "");
  }, [entry]);

  if (!entry) return null;

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await api(`entries/${entry.id}`, {
        method: "PATCH",
        body: { amount, note, category, kind, date },
      });
      toast.success(t.saved);
      onSaved?.();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await api(`entries/${entry.id}`, { method: "DELETE" });
      toast.success(t.delete);
      onSaved?.();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={Boolean(entry)} onClose={onClose} title={t.edit} subtitle={entryWhen(entry, t.loggedOn)}>
      <form onSubmit={save} className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label={t.amount}>
            <Input
              type="number"
              step="0.01"
              min="0.01"
              numeric
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </Field>
          <Field label={t.kind}>
            <Select value={kind} onChange={(e) => setKind(e.target.value)}>
              {Object.keys(t.kinds).map((item) => (
                <option key={item} value={item}>
                  {t.kinds[item]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t.note} className="sm:col-span-2">
            <Input value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Field label={t.category}>
            <Input
              list="edit-categories"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            />
            <datalist id="edit-categories">
              {categories.map((c) => (
                <option key={c} value={c} />
              ))}
            </datalist>
          </Field>
          <Field label={t.date}>
            <Input
              type="date"
              numeric
              value={date}
              onChange={(e) => setDate(e.target.value)}
              required
            />
          </Field>
        </div>

        <div className="flex items-center justify-between gap-2 pt-3 border-t border-line">
          <Button variant="danger" onClick={remove} disabled={busy}>
            <Icon name="trash" className="w-3.5 h-3.5" />
            {t.delete}
          </Button>
          <div className="flex items-center gap-2">
            {entry.trace && (
              <Button variant="ghost" onClick={() => openTrace(entry.trace)}>
                <Icon name="traces" className="w-3.5 h-3.5" />
                {t.tracesUi.open}
              </Button>
            )}
            <Button variant="secondary" onClick={onClose}>
              {t.cancel}
            </Button>
            <Button type="submit" disabled={busy}>
              {busy ? t.saving : t.save}
            </Button>
          </div>
        </div>
      </form>
    </Sheet>
  );
}
