import { useState } from "react";
import { toast } from "sonner";
import { api } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { IconChevron } from "../ui/Icons.jsx";
import { Badge, Button, Input } from "../ui/ui.jsx";

const VALID_KINDS = new Set(["free", "fixed", "goal", "to_person", "from_person"]);
const WINDOWS = ["morning", "afternoon", "evening", "night"];
const RANGE_PROPS = { type: "number", step: "0.01", min: "0", className: "num", dir: "ltr" };

const bucketFromTime = (hhmm) => {
  const m = /^(\d{1,2}):(\d{2})/.exec(String(hhmm || "").trim());
  const mins = m ? Number(m[1]) * 60 + Number(m[2]) : 360;
  if (mins >= 300 && mins <= 719) return "morning";
  if (mins >= 720 && mins <= 1019) return "afternoon";
  return mins >= 1020 && mins <= 1319 ? "evening" : "night";
};

const toPt = (v) => (v !== "" && Number(v) >= 0 ? Math.round(Number(v) * 100) : null);
const chipCls = (on) =>
  `min-h-8 px-2.5 py-1 rounded-full border text-xs font-medium transition-colors ${on ? "bg-brand text-brand-ink border-brand" : "bg-surface text-muted border-border hover:text-ink"}`;

function buildPayload(s, ctx, r) {
  const rawPat = s.useRaw ? s.rawPat.trim() : "";
  const kw = s.useKw ? s.kw.trim() : "";
  const pt = Math.round(ctx.amount * 100);
  const approx = s.amtMode === "approx" && ctx.amount > 0;
  const rng = s.amtMode === "range";
  const minPt = rng ? toPt(s.minAmt) : null;
  const maxPt = rng ? toPt(s.maxAmt) : null;
  const conds = {
    ...(s.useM && ctx.merchantId ? { merchant_id: ctx.merchantId } : {}),
    ...(rawPat ? { raw_payee_pattern: rawPat } : {}),
    ...(approx ? { min_amount_pt: Math.max(0, pt - 200), max_amount_pt: pt + 200 } : {}),
    ...(minPt !== null ? { min_amount_pt: minPt } : {}),
    ...(maxPt !== null ? { max_amount_pt: maxPt } : {}),
    ...(kw ? { keyword: kw } : {}),
    ...(s.useTm && s.win ? { time_window: s.win } : {}),
  };
  const acts = {
    ...(s.outN && ctx.note ? { set_note: ctx.note } : {}),
    ...(s.outM && ctx.merchant && ctx.rawMerchantId ? { set_merchant_id: ctx.rawMerchantId } : {}),
    ...(s.outM && ctx.merchant ? { set_merchant_name: ctx.merchant } : {}),
    ...(s.outC && ctx.category && ctx.categoryId ? { set_category_id: ctx.categoryId } : {}),
    ...(s.outC && ctx.category ? { set_category_name: ctx.category } : {}),
    ...(s.outK && ctx.canKind ? { set_kind: ctx.kind } : {}),
  };
  const first =
    (s.useM && (ctx.merchant || ctx.merchantId)) ||
    rawPat ||
    (approx && `~${ctx.amount}`) ||
    kw ||
    (s.useTm && (r.timeWindows[s.win] || s.win));
  const out = [acts.set_note, acts.set_merchant_name, acts.set_category_name, acts.set_kind]
    .filter(Boolean)
    .join(" · ");
  return { conds, acts, label: [first || out, out].filter(Boolean).join(" -> ").slice(0, 80) };
}

const initState = (ctx) => ({
  useM: Boolean(ctx.merchantId),
  useRaw: !ctx.merchantId && Boolean(ctx.rawNote),
  rawPat: ctx.rawNote,
  amtMode: "",
  minAmt: ctx.amount > 0 ? String(Math.max(0, ctx.amount - 2)) : "",
  maxAmt: ctx.amount > 0 ? String(ctx.amount + 2) : "",
  useKw: !ctx.merchantId && !ctx.rawNote && Boolean(ctx.note),
  kw: ctx.note,
  useTm: false,
  win: bucketFromTime(ctx.time),
  outN: Boolean(ctx.note),
  outM: Boolean(ctx.merchant),
  outC: Boolean(ctx.category),
  outK: false,
});

export function RememberRuleBuilder(props) {
  const { entry, merchant = "", merchantId = "", category = "", categoryId = "" } = props;
  const { note = "", kind = "", amount = "", time = "", onSavedRule } = props;
  const { t } = useLanguage();
  const r = t.rememberUi;
  const ctx = {
    rawNote: String(entry?.raw_note || "").trim(),
    merchant: merchant.trim(),
    rawMerchantId: merchantId,
    merchantId: merchantId || entry?.merchant_id || entry?.merchant_key || merchant.trim(),
    note: note.trim(),
    category: category.trim(),
    categoryId,
    kind,
    amount: Number(amount) || 0,
    time: time || entry?.time || "",
    canKind: VALID_KINDS.has(kind),
  };
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [s, setS] = useState(() => initState(ctx));
  const patch = (next) => setS((prev) => ({ ...prev, ...next }));

  function toggleOpen() {
    if (!open) {
      patch({
        rawPat: s.rawPat || ctx.rawNote,
        kw: s.kw || ctx.note,
        minAmt: !s.minAmt && ctx.amount > 0 ? String(Math.max(0, ctx.amount - 2)) : s.minAmt,
        maxAmt: !s.maxAmt && ctx.amount > 0 ? String(ctx.amount + 2) : s.maxAmt,
        win: bucketFromTime(ctx.time),
      });
    }
    setOpen((v) => !v);
  }

  async function saveRule() {
    const { conds, acts, label } = buildPayload(s, ctx, r);
    if (!Object.keys(conds).length || !Object.keys(acts).length) return toast.error(r.needCondAct);
    setBusy(true);
    try {
      const res = await api("memories", { method: "POST", body: { label, ...conds, ...acts } });
      toast.success(r.ruleSaved(label));
      setOpen(false);
      onSavedRule?.(res?.memory || null);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const matched = Boolean(entry?.memory_rule_id || entry?.memory_reason);
  const hasAny =
    ctx.merchantId || ctx.rawNote || ctx.note || ctx.category || ctx.amount > 0 || ctx.canKind;
  if (!matched && !hasAny) return null;

  const chip = (k, lbl, on, next) => (
    <button key={k} type="button" onClick={() => patch(next)} className={chipCls(on)}>
      <bdi>{lbl}</bdi>
    </button>
  );
  const outRows = [
    ctx.note && ["n", `${r.outNote}: ${ctx.note}`, s.outN, { outN: !s.outN }],
    ctx.merchant && ["m", `${r.outMerchant}: ${ctx.merchant}`, s.outM, { outM: !s.outM }],
    ctx.category && ["c", `${r.outCategory}: ${ctx.category}`, s.outC, { outC: !s.outC }],
    ctx.canKind && ["k", `${r.outKind}: ${t.kinds[kind] || kind}`, s.outK, { outK: !s.outK }],
  ].filter(Boolean);
  const setAmt = (m) => ({ amtMode: s.amtMode === m ? "" : m });
  const rangeEl = s.amtMode === "range" && (
    <div className="grid grid-cols-2 gap-2">
      <Input
        {...RANGE_PROPS}
        placeholder={r.min}
        value={s.minAmt}
        onChange={(e) => patch({ minAmt: e.target.value })}
      />
      <Input
        {...RANGE_PROPS}
        placeholder={r.max}
        value={s.maxAmt}
        onChange={(e) => patch({ maxAmt: e.target.value })}
      />
    </div>
  );

  return (
    <div className="sm:col-span-2 rounded-panel border border-border bg-ground/40">
      {matched && (
        <div className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 border-b border-border text-xs">
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <Badge tone="brand">{r.matchedBadge}</Badge>
            {entry.memory_reason && (
              <bdi className="text-muted truncate">{entry.memory_reason}</bdi>
            )}
          </div>
          <a href="#categories" className="text-brand hover:underline shrink-0">
            {r.manageRules}
          </a>
        </div>
      )}
      <button
        type="button"
        onClick={toggleOpen}
        aria-expanded={open}
        className="w-full min-h-10 px-3.5 py-2 flex items-center justify-between gap-2 text-start hover:bg-raised/50 rounded-panel transition-colors"
      >
        <div className="min-w-0">
          <span className="text-sm font-medium text-ink">{r.title}</span>
          <span className="ms-2 text-xs text-faint">{r.subtitle}</span>
        </div>
        <IconChevron
          className={`w-4 h-4 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`}
        />
      </button>
      {open && (
        <div className="px-3.5 pb-3.5 pt-2.5 border-t border-border space-y-3 text-xs">
          <div className="space-y-2">
            <div className="font-medium text-muted">{r.when}</div>
            <div className="flex flex-wrap gap-1.5">
              {ctx.merchantId && chip("m", r.condMerchant, s.useM, { useM: !s.useM })}
              {ctx.rawNote && chip("raw", r.condRaw, s.useRaw, { useRaw: !s.useRaw })}
              {ctx.amount > 0 &&
                chip(
                  "app",
                  r.condAmountApprox(ctx.amount),
                  s.amtMode === "approx",
                  setAmt("approx"),
                )}
              {chip("rng", r.condAmountRange, s.amtMode === "range", setAmt("range"))}
              {chip("kw", r.condKeyword, s.useKw, { useKw: !s.useKw })}
              {chip("tm", r.condTime, s.useTm, { useTm: !s.useTm })}
            </div>
            {s.useRaw && ctx.rawNote && (
              <Input
                value={s.rawPat}
                onChange={(e) => patch({ rawPat: e.target.value })}
                dir="auto"
              />
            )}
            {rangeEl}
            {s.useKw && (
              <Input value={s.kw} onChange={(e) => patch({ kw: e.target.value })} dir="auto" />
            )}
            {s.useTm && (
              <div className="flex flex-wrap gap-1.5">
                {WINDOWS.map((w) => chip(w, r.timeWindows[w], s.win === w, { win: w }))}
              </div>
            )}
          </div>
          <div className="space-y-2">
            <div className="font-medium text-muted">{r.thenSet}</div>
            <div className="flex flex-wrap gap-1.5">
              {outRows.map(([k, lbl, on, next]) => chip(k, lbl, on, next))}
            </div>
          </div>
          <div className="flex justify-end pt-1">
            <Button type="button" size="sm" variant="primary" disabled={busy} onClick={saveRule}>
              {busy ? r.savingRule : r.saveRule}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
