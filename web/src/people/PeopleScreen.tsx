import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { Friend, PersonItem } from "@/types/domain";
import { egp } from "@/ui/money";
import {
  Badge,
  Button,
  DividedStrip,
  EmptyState,
  ErrorBlock,
  HelpPopover,
  MoneyValue,
  PageHeader,
  Panel,
  SkeletonRows,
} from "@/ui/ui";
import { FriendsPanel } from "./FriendsPanel";

interface LinkedFriend extends Friend {
  friend_id: string;
}

interface PeopleSummary {
  owed_to_me_pt?: number;
  i_owe_pt?: number;
  net_pt?: number;
}

interface PersonFormula {
  positive_pt?: number;
  negative_pt?: number;
}

interface PeopleResponse {
  people?: PersonItem[];
  friends?: LinkedFriend[];
  summary?: PeopleSummary;
  formula?: Record<string, PersonFormula>;
}

export function PeopleScreen() {
  const { t, tr } = useLanguage();
  const [people, setPeople] = useState<PersonItem[]>([]);
  const [friends, setFriends] = useState<LinkedFriend[]>([]);
  const [summary, setSummary] = useState<PeopleSummary>({
    owed_to_me_pt: 0,
    i_owe_pt: 0,
    net_pt: 0,
  });
  const [formulaByKey, setFormulaByKey] = useState<Record<string, PersonFormula>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyKey, setBusyKey] = useState("");

  const load = useCallback(async () => {
    try {
      setError("");
      const res = await api<PeopleResponse>("people");
      const list = res?.people || [];
      setPeople(list);
      setFriends(res?.friends || []);
      setSummary(res?.summary || { owed_to_me_pt: 0, i_owe_pt: 0, net_pt: 0 });
      setFormulaByKey(res?.formula || {});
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

  async function settle(key: string, action: "forgive" | "keep") {
    setBusyKey(key);
    try {
      await api(`people/${encodeURIComponent(key)}/settle`, {
        method: "POST",
        body: { action },
      });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyKey("");
    }
  }

  async function linkFriend(key: string, friendId: string) {
    setBusyKey(key);
    try {
      await api(`people/${encodeURIComponent(key)}/link`, {
        method: "POST",
        body: { friend_id: friendId || "" },
      });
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
            value: egp(summary.owed_to_me_pt || 0),
            unit: t.egp,
            toneClass: (summary.owed_to_me_pt || 0) > 0 ? "text-positive" : "text-ink",
            help: (
              <HelpPopover
                title={t.withPeople}
                body={t.peopleFormulaExplain({
                  owedToMe: `${egp(summary.owed_to_me_pt || 0)} ${t.egp}`,
                  iOwe: `${egp(summary.i_owe_pt || 0)} ${t.egp}`,
                  net: `${egp(summary.net_pt || 0)} ${t.egp}`,
                })}
              />
            ),
          },
          {
            key: "owing",
            label: t.peopleSummaryOwing,
            value: egp(summary.i_owe_pt || 0),
            unit: t.egp,
            toneClass: (summary.i_owe_pt || 0) > 0 ? "text-negative" : "text-ink",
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
            const personFormula = formulaByKey[person.key] || {};
            return (
              <div
                key={person.key}
                className="p-4 sm:px-5 flex flex-wrap items-center justify-between gap-4"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <span className="text-[15px] font-semibold text-ink">
                      {tr(person.name || person.key)}
                    </span>
                    <Badge tone={tone}>{statusText}</Badge>
                    {person.friend_handle && (
                      <Badge tone="brand">
                        <span dir="ltr">@{person.friend_handle}</span>
                      </Badge>
                    )}
                    <HelpPopover
                      title={tr(person.name || person.key)}
                      body={t.personFormulaExplain({
                        name: tr(person.name || person.key),
                        positive: `${egp(personFormula.positive_pt || 0)} ${t.egp}`,
                        negative: `${egp(personFormula.negative_pt || 0)} ${t.egp}`,
                        net: `${egp(person.balance_pt || 0)} ${t.egp}`,
                      })}
                    />
                  </div>
                  <p className="text-xs text-faint">
                    {bal > 0 ? t.forgiveHint : bal < 0 ? t.keepHint : t.settled}
                  </p>
                  {friends.length > 0 && (
                    <div className="pt-1">
                      <select
                        aria-label={t.friendsUi.linkFriend}
                        value={person.friend_user_id || ""}
                        disabled={busyKey === person.key}
                        onChange={(e) => linkFriend(person.key, e.target.value)}
                        className="h-7 px-2 rounded-control border border-control bg-surface text-xs text-ink"
                      >
                        <option value="">
                          {person.friend_user_id
                            ? t.friendsUi.unlinkFriend
                            : t.friendsUi.linkFriend}
                        </option>
                        {friends.map((fr) => (
                          <option key={fr.friend_id} value={fr.friend_id}>
                            {fr.display_name || fr.handle} (@{fr.handle})
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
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

      <FriendsPanel onChanged={load} />
    </div>
  );
}
