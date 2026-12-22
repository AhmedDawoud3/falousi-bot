import type { Dispatch, SetStateAction } from "react";
import type { Dict, Friend, PersonItem } from "@/types/domain";
import { IconPlus, IconTrash } from "@/ui/Icons";
import { egp } from "@/ui/money";
import { Button, Input } from "@/ui/ui";

export interface ShareDraftRow {
  person: string;
  amount: string;
  paid?: boolean;
}

export interface ShareListEditorProps {
  splitOn: boolean;
  setSplitOn: Dispatch<SetStateAction<boolean>>;
  paidBy: string;
  setPaidBy: Dispatch<SetStateAction<string>>;
  others: ShareDraftRow[];
  setOthers: Dispatch<SetStateAction<ShareDraftRow[]>>;
  parsedAmount: number;
  people?: PersonItem[];
  friends?: Friend[];
  datalistId?: string;
  t: Dict;
}

export function ShareListEditor({
  splitOn,
  setSplitOn,
  paidBy,
  setPaidBy,
  others,
  setOthers,
  parsedAmount,
  people = [],
  friends = [],
  datalistId,
  t,
}: ShareListEditorProps) {
  const othersTotal = others.reduce((acc, o) => acc + (Number(o.amount) || 0), 0);
  const myShare = paidBy === "other" ? parsedAmount : Math.max(0, parsedAmount - othersTotal);

  function pickFriendChip(handle: string) {
    const mention = `@${handle}`;
    setOthers((prev) => {
      const emptyIdx = prev.findIndex((row) => !String(row.person || "").trim());
      if (emptyIdx >= 0) {
        return prev.map((row, idx) => (idx === emptyIdx ? { ...row, person: mention } : row));
      }
      return [...prev, { person: mention, amount: "", paid: false }];
    });
  }

  return (
    <div className="pt-2 border-t border-rule space-y-3">
      <label className="flex items-center gap-2 text-sm text-ink cursor-pointer">
        <input
          type="checkbox"
          checked={splitOn}
          onChange={(e) => {
            setSplitOn(e.target.checked);
            if (e.target.checked && others.length === 0) {
              setOthers([{ person: "", amount: "", paid: false }]);
            }
          }}
          className="w-4 h-4 accent-brand"
        />
        <span>{t.SharedWith}</span>
      </label>

      {splitOn && (
        <div className="space-y-2.5 bg-raised/70 border border-rule rounded-panel p-3">
          <div className="flex items-center justify-between text-xs text-muted">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setPaidBy("me")}
                className={paidBy === "me" ? "text-ink font-semibold" : "text-faint"}
              >
                {t.iPaid}
              </button>
              <button
                type="button"
                onClick={() => setPaidBy("other")}
                className={paidBy === "other" ? "text-ink font-semibold" : "text-faint"}
              >
                {t.theyPaid}
              </button>
            </div>
            <span className="num">
              {t.myPart}: {egp(Math.round(myShare * 100))} {t.egp}
            </span>
          </div>

          {others.map((o, i) => (
            <div key={i} className="grid grid-cols-12 gap-2 items-center">
              <div className="col-span-6">
                <Input
                  compact
                  list={datalistId}
                  placeholder={t.personName}
                  value={o.person}
                  onChange={(e) =>
                    setOthers((prev) =>
                      prev.map((row, idx) =>
                        idx === i ? { ...row, person: e.target.value } : row,
                      ),
                    )
                  }
                />
              </div>
              <div className="col-span-4">
                <Input
                  compact
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  placeholder={t.personPart}
                  value={o.amount}
                  onChange={(e) =>
                    setOthers((prev) =>
                      prev.map((row, idx) =>
                        idx === i ? { ...row, amount: e.target.value } : row,
                      ),
                    )
                  }
                  className="num"
                />
              </div>
              <div className="col-span-2 flex justify-end">
                <button
                  type="button"
                  onClick={() => setOthers((prev) => prev.filter((_, idx) => idx !== i))}
                  className="p-1.5 text-faint hover:text-negative"
                  aria-label={t.delete}
                >
                  <IconTrash />
                </button>
              </div>
            </div>
          ))}

          <Button
            type="button"
            size="xs"
            variant="secondary"
            onClick={() => setOthers((prev) => [...prev, { person: "", amount: "", paid: false }])}
          >
            <IconPlus className="w-3.5 h-3.5" />
            <span>{t.addPerson}</span>
          </Button>
          {friends.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              {friends.map((fr) => (
                <button
                  key={String(fr.friend_id || fr.handle || fr.id || "")}
                  type="button"
                  onClick={() => pickFriendChip(String(fr.handle || ""))}
                  className="px-2 py-0.5 rounded-chip border border-border bg-surface hover:border-brand text-xs text-ink"
                  dir="ltr"
                >
                  @{fr.handle}
                </button>
              ))}
            </div>
          )}
          {(people.length > 0 || friends.length > 0) && datalistId && (
            <datalist id={datalistId}>
              {friends.map((fr) => (
                <option key={`fr-${fr.handle}`} value={`@${fr.handle}`}>
                  {fr.display_name || fr.handle}
                </option>
              ))}
              {people.map((p) => (
                <option key={p.key || p.name} value={p.name || p.key} />
              ))}
            </datalist>
          )}
        </div>
      )}
    </div>
  );
}
