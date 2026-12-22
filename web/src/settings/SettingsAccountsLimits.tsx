import type { Dispatch, FormEvent, SetStateAction } from "react";
import { useLanguage } from "@/i18n";
import type { Account } from "@/types/domain";
import { IconPlus } from "@/ui/Icons";
import { Badge, Button, EmptyState, Field, Input, MoneyValue, Select } from "@/ui/ui";
import { SettingsRow } from "./SettingsRow";

export interface SettingsAccount extends Account {
  archived?: boolean;
  is_default?: boolean;
  opening_balance_pt?: number;
}

export interface SettingsCategory {
  key: string;
  name?: string;
  depth?: number;
  limit_pt?: number | null;
  [key: string]: unknown;
}

export interface EditingAccount {
  id: string;
  name: string;
  openingBalance: string;
}

export interface NewAccountDraft {
  name: string;
  type: string;
  balance: string;
}

export interface SettingsAccountsLimitsProps {
  accounts: SettingsAccount[];
  editingAcc: EditingAccount | null;
  setEditingAcc: Dispatch<SetStateAction<EditingAccount | null>>;
  saveEditAccount: (e: FormEvent<HTMLFormElement>) => void;
  savingAccId: string;
  startEditAccount: (acc: SettingsAccount) => void;
  updateAccount: (id: string, body: Record<string, unknown>) => Promise<boolean>;
  addAccount: (e: FormEvent<HTMLFormElement>) => void;
  newAccount: NewAccountDraft;
  setNewAccount: Dispatch<SetStateAction<NewAccountDraft>>;
  categories: SettingsCategory[];
  catLimits: Record<string, string>;
  setCatLimits: Dispatch<SetStateAction<Record<string, string>>>;
  saveCategoryLimit: (key: string) => void;
}

export function SettingsAccountsLimits({
  accounts,
  editingAcc,
  setEditingAcc,
  saveEditAccount,
  savingAccId,
  startEditAccount,
  updateAccount,
  addAccount,
  newAccount,
  setNewAccount,
  categories,
  catLimits,
  setCatLimits,
  saveCategoryLimit,
}: SettingsAccountsLimitsProps) {
  const { t, tr } = useLanguage();
  return (
    <>
      <SettingsRow title={t.accounts} description={t.accountsDesc}>
        <div className="space-y-4">
          {accounts.length > 0 && (
            <div className="divide-y divide-rule">
              {accounts.map((acc) => {
                const isEditing = editingAcc?.id === acc.id;
                const editTrimmedName = isEditing ? editingAcc.name.trim() : "";
                const editRawBal = isEditing ? String(editingAcc.openingBalance ?? "").trim() : "";
                const editParsedBal = editRawBal === "" ? 0 : Number(editRawBal);
                const editInvalid =
                  !editTrimmedName || !Number.isFinite(editParsedBal) || editParsedBal < 0;
                return (
                  <div key={acc.id} className="py-2.5 space-y-2.5 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={`font-medium ${acc.archived ? "text-faint line-through" : "text-ink"}`}
                          >
                            {tr(acc.name)}
                          </span>
                          <Badge tone="neutral">
                            {(acc.type && t.chatUi.accountTypes[acc.type]) || acc.type}
                          </Badge>
                          {acc.is_default && <Badge tone="brand">{t.defaultAccount}</Badge>}
                        </div>
                        {!isEditing &&
                          acc.type !== "investment" &&
                          (acc.opening_balance_pt || 0) > 0 && (
                            <div className="text-xs text-faint mt-0.5 flex items-center gap-1">
                              <span>{t.openingBalance}:</span>
                              <MoneyValue
                                pt={acc.opening_balance_pt}
                                className="text-muted font-normal"
                              />
                            </div>
                          )}
                      </div>
                      <div className="flex items-center gap-2">
                        {acc.type === "investment" && acc.has_valuation === false ? (
                          <span className="text-xs text-faint">—</span>
                        ) : (
                          <MoneyValue
                            pt={acc.value_pt ?? acc.balance_pt ?? acc.opening_balance_pt ?? 0}
                            className="font-semibold text-ink"
                          />
                        )}
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => (isEditing ? setEditingAcc(null) : startEditAccount(acc))}
                        >
                          {isEditing ? t.cancel : t.edit}
                        </Button>
                        {!acc.is_default && !acc.archived && (
                          <Button
                            size="xs"
                            variant="ghost"
                            onClick={() => updateAccount(acc.id, { is_default: true })}
                          >
                            {t.setDefault}
                          </Button>
                        )}
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => updateAccount(acc.id, { archived: !acc.archived })}
                        >
                          {acc.archived ? t.expand : t.archive}
                        </Button>
                      </div>
                    </div>

                    {isEditing && (
                      <form
                        onSubmit={saveEditAccount}
                        className="rounded-control bg-ground border border-border p-3 grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end"
                      >
                        <div className="sm:col-span-5">
                          <Field label={t.accountName}>
                            <Input
                              compact
                              required
                              maxLength={40}
                              value={editingAcc.name}
                              onChange={(e) =>
                                setEditingAcc((cur) => cur && { ...cur, name: e.target.value })
                              }
                            />
                          </Field>
                        </div>
                        <div className="sm:col-span-4">
                          <Field label={`${t.openingBalance} (${t.egp})`}>
                            <Input
                              compact
                              type="number"
                              step="0.01"
                              min="0"
                              inputMode="decimal"
                              value={editingAcc.openingBalance}
                              onChange={(e) =>
                                setEditingAcc(
                                  (cur) => cur && { ...cur, openingBalance: e.target.value },
                                )
                              }
                              className="num"
                            />
                          </Field>
                        </div>
                        <div className="sm:col-span-3 flex items-center justify-end gap-2">
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            disabled={savingAccId === acc.id}
                            onClick={() => setEditingAcc(null)}
                          >
                            {t.cancel}
                          </Button>
                          <Button
                            type="submit"
                            size="sm"
                            variant="primary"
                            disabled={savingAccId === acc.id || editInvalid}
                          >
                            {savingAccId === acc.id ? t.saving : t.save}
                          </Button>
                        </div>
                      </form>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          <form
            onSubmit={addAccount}
            className="pt-3 border-t border-rule grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end"
          >
            <div className="sm:col-span-5">
              <Field label={t.accountName}>
                <Input
                  compact
                  value={newAccount.name}
                  onChange={(e) => setNewAccount((a) => ({ ...a, name: e.target.value }))}
                />
              </Field>
            </div>
            <div className="sm:col-span-3">
              <Field label={t.accountType}>
                <Select
                  compact
                  value={newAccount.type}
                  onChange={(e) => setNewAccount((a) => ({ ...a, type: e.target.value }))}
                >
                  <option value="bank">{t.chatUi.accountTypes.bank}</option>
                  <option value="wallet">{t.chatUi.accountTypes.wallet}</option>
                  <option value="cash">{t.chatUi.accountTypes.cash}</option>
                  <option value="investment">{t.chatUi.accountTypes.investment}</option>
                </Select>
              </Field>
            </div>
            <div className="sm:col-span-2">
              <Field label={t.openingBalance}>
                <Input
                  compact
                  type="number"
                  step="0.01"
                  inputMode="decimal"
                  value={newAccount.balance}
                  onChange={(e) => setNewAccount((a) => ({ ...a, balance: e.target.value }))}
                  className="num"
                />
              </Field>
            </div>
            <div className="sm:col-span-2">
              <Button type="submit" size="sm" variant="secondary" className="w-full">
                <IconPlus className="w-4 h-4" />
                <span>{t.addAccount}</span>
              </Button>
            </div>
          </form>
        </div>
      </SettingsRow>

      <SettingsRow title={t.categoryLimits} description={t.categoryLimitsDesc}>
        {categories.length > 0 ? (
          <div className="divide-y divide-rule">
            {categories.map((cat) => (
              <div
                key={cat.key}
                className="py-2 flex flex-wrap items-center justify-between gap-3"
                style={{ paddingInlineStart: `${Math.max(0, (cat.depth || 1) - 1) * 16}px` }}
              >
                <span
                  className={`text-sm ${(cat.depth || 1) > 1 ? "text-muted" : "font-medium text-ink"}`}
                >
                  {tr(cat.name)}
                </span>
                <div className="flex items-center gap-2">
                  <Input
                    compact
                    type="number"
                    step="0.01"
                    inputMode="decimal"
                    value={catLimits[cat.key] ?? ""}
                    onChange={(e) => setCatLimits((m) => ({ ...m, [cat.key]: e.target.value }))}
                    placeholder={t.noLimit}
                    className="w-28 num"
                  />
                  <Button size="xs" variant="secondary" onClick={() => saveCategoryLimit(cat.key)}>
                    {t.save}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={t.noEntries} />
        )}
      </SettingsRow>
    </>
  );
}
