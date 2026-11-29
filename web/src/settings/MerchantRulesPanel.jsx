import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { egp } from "../ui/money.js";
import { Badge, Select } from "../ui/ui.jsx";

export function MerchantRulesPanel() {
  const { t, tr } = useLanguage();
  const [merchants, setMerchants] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await api("merchants");
      setMerchants(res?.merchants || []);
    } catch {
      // Ignore silent background load errors; settings still works.
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  async function setRuleMode(m, mode) {
    setBusyKey(m.key);
    try {
      const res = await api(`merchants/${encodeURIComponent(m.key)}`, {
        method: "PATCH",
        body: { rule_mode: mode },
      });
      if (res?.merchant) {
        setMerchants((prev) => prev.map((x) => (x.key === m.key ? res.merchant : x)));
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyKey("");
    }
  }

  async function removeAmountRule(m, idx) {
    setBusyKey(m.key);
    try {
      const res = await api(`merchants/${encodeURIComponent(m.key)}/amount-rules/${idx}`, {
        method: "DELETE",
      });
      if (res?.merchant) {
        setMerchants((prev) => prev.map((x) => (x.key === m.key ? res.merchant : x)));
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyKey("");
    }
  }

  if (loading) {
    return <p className="text-xs text-faint">…</p>;
  }
  if (!merchants.length) {
    return <p className="text-xs text-faint">{t.merchantRulesUi.empty}</p>;
  }

  return (
    <div className="divide-y divide-rule text-xs">
      {merchants.map((m) => (
        <div key={m.key} className="py-3 first:pt-0 last:pb-0 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="font-semibold text-ink text-sm truncate">{tr(m.name)}</div>
              <div className="text-[11px] text-faint flex flex-wrap items-center gap-1.5">
                {m.category && <span>{tr(m.category)}</span>}
                {m.default_kind && <span>· {t.kinds[m.default_kind] || m.default_kind}</span>}
                <span className="num">
                  ({m.count} {t.learnedTimes})
                </span>
              </div>
            </div>

            <div className="w-36 shrink-0">
              <Select
                compact
                disabled={busyKey === m.key}
                value={m.rule_mode || "auto"}
                onChange={(e) => setRuleMode(m, e.target.value)}
              >
                <option value="auto">{t.merchantRulesUi.modes.auto}</option>
                <option value="fixed">{t.merchantRulesUi.modes.fixed}</option>
                <option value="mixed">{t.merchantRulesUi.modes.mixed}</option>
                <option value="variable">{t.merchantRulesUi.modes.variable}</option>
              </Select>
            </div>
          </div>

          {m.amount_rules?.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {m.amount_rules.map((r, idx) => (
                <span
                  key={`${r.pt}-${idx}`}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-border bg-ground text-[11px] text-ink"
                >
                  <span className="num font-medium" dir="ltr">
                    {egp(r.pt)} {t.egp}
                  </span>
                  <span className="text-faint">→</span>
                  <span>{tr(r.category || r.note)}</span>
                  <button
                    type="button"
                    disabled={busyKey === m.key}
                    onClick={() => removeAmountRule(m, idx)}
                    aria-label={t.delete}
                    className="text-faint hover:text-negative ms-0.5"
                  >
                    ✕
                  </button>
                </span>
              ))}
            </div>
          )}

          {m.aliases?.length > 1 && (
            <div className="flex flex-wrap items-center gap-1">
              {m.aliases.slice(0, 5).map((a) => (
                <Badge key={a} tone="neutral">
                  {a}
                </Badge>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
