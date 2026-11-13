import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  MoneyValue,
  PageHeader,
  Panel,
  SkeletonRows,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp } from "../lib/money.js";

export function PeopleScreen() {
  const { t, tr } = useLanguage();
  const [people, setPeople] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api("people");
      setPeople(res?.people || []);
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  const summary = useMemo(() => {
    let owedToMe = 0;
    let iOwe = 0;
    for (const p of people) {
      const bal = p.balance_pt || 0;
      if (bal > 0) owedToMe += bal;
      else if (bal < 0) iOwe += Math.abs(bal);
    }
    return { owedToMe, iOwe };
  }, [people]);

  async function settle(key, action) {
    setBusyKey(key);
    try {
      await api(`people/${encodeURIComponent(key)}/settle`, {
        method: "POST",
        body: { action },
      });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyKey("");
    }
  }

  if (loading && people.length === 0) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.people} />
        <Panel>
          <SkeletonRows rows={4} />
        </Panel>
      </div>
    );
  }

  if (error && people.length === 0) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.people} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader title={t.nav.people} subtitle={t.navDesc.people} />

      <DividedStrip
        colsClass="grid-cols-2"
        items={[
          {
            key: "owed",
            label: t.peopleSummaryOwed,
            value: egp(summary.owedToMe),
            unit: t.egp,
            toneClass: summary.owedToMe > 0 ? "text-positive" : "text-ink",
          },
          {
            key: "owing",
            label: t.peopleSummaryOwing,
            value: egp(summary.iOwe),
            unit: t.egp,
            toneClass: summary.iOwe > 0 ? "text-negative" : "text-ink",
          },
        ]}
      />

      {people.length === 0 ? (
        <EmptyState message={t.noPeople} />
      ) : (
        <Panel padding="p-0" className="divide-y divide-rule">
          {people.map((person) => {
            const bal = person.balance_pt || 0;
            const settled = bal === 0;
            const statusText = settled ? t.settled : bal > 0 ? t.owesMe : t.iOwe;
            const tone = settled ? "neutral" : bal > 0 ? "positive" : "negative";
            return (
              <div
                key={person.key}
                className="p-4 sm:px-5 flex flex-wrap items-center justify-between gap-4"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2.5">
                    <span className="text-[15px] font-semibold text-ink">{tr(person.name || person.key)}</span>
                    <Badge tone={tone}>{statusText}</Badge>
                  </div>
                  <p className="text-xs text-faint">
                    {bal > 0 ? t.forgiveHint : bal < 0 ? t.keepHint : t.settled}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-3 shrink-0">
                  <MoneyValue
                    pt={Math.abs(bal)}
                    className={`text-base font-semibold ${
                      settled ? "text-faint" : bal > 0 ? "text-positive" : "text-negative"
                    }`}
                  />
                  {!settled && (
                    <div className="flex items-center gap-1.5">
                      {bal > 0 && (
                        <Button
                          size="xs"
                          variant="secondary"
                          disabled={busyKey === person.key}
                          onClick={() => settle(person.key, "forgive")}
                        >
                          {t.forgive}
                        </Button>
                      )}
                      <Button
                        size="xs"
                        variant="ghost"
                        disabled={busyKey === person.key}
                        onClick={() => settle(person.key, "keep")}
                      >
                        {t.keepIt}
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </Panel>
      )}
    </div>
  );
}
