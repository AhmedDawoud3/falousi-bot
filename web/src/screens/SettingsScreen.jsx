import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { IconPlus } from "../components/Icons.jsx";
import {
  Badge,
  Button,
  EmptyState,
  ErrorBlock,
  Field,
  Input,
  MoneyValue,
  PageHeader,
  Panel,
  Segmented,
  Select,
  SkeletonRows,
  Textarea,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { fromEgpInput } from "../lib/money.js";

function SettingsRow({ title, description, children }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 lg:gap-8 py-6 border-b border-rule last:border-b-0 items-start">
      <div className="lg:col-span-5 space-y-1">
        <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
        {description && <p className="text-[13px] text-muted leading-relaxed">{description}</p>}
      </div>
      <div className="lg:col-span-7 min-w-0">
        <Panel>{children}</Panel>
      </div>
    </div>
  );
}

export function SettingsScreen() {
  const { lang, setLang, theme, setTheme, t, tr } = useLanguage();
  const [settings, setSettings] = useState(null);
  const [learned, setLearned] = useState({ lessons: [], notes: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [budget, setBudget] = useState("");
  const [profile, setProfile] = useState("");
  const [newAccount, setNewAccount] = useState({ name: "", type: "bank", balance: "" });
  const [catLimits, setCatLimits] = useState({});
  const [savingBudget, setSavingBudget] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const [s, l] = await Promise.all([api("settings"), api("learned").catch(() => ({ lessons: [], notes: [] }))]);
      setSettings(s);
      setLearned(l || { lessons: [], notes: [] });
      setBudget(fromEgpInput(s?.budget_pt));
      setProfile(s?.profile || "");
      const limits = {};
      for (const c of s?.categories || []) {
        limits[c.key] = fromEgpInput(c.limit_pt);
      }
      setCatLimits(limits);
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

  async function saveGeneral(patch) {
    setSavingBudget(true);
    try {
      await api("settings", { method: "PATCH", body: patch });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingBudget(false);
    }
  }

  async function addAccount(e) {
    e.preventDefault();
    if (!newAccount.name.trim()) return;
    try {
      await api("accounts", {
        method: "POST",
        body: {
          name: newAccount.name.trim(),
          type: newAccount.type,
          opening_balance: Number(newAccount.balance) || 0,
        },
      });
      setNewAccount({ name: "", type: "bank", balance: "" });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function updateAccount(id, body) {
    try {
      await api(`accounts/${encodeURIComponent(id)}`, { method: "PATCH", body });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function saveCategoryLimit(key) {
    try {
      const raw = catLimits[key];
      await api(`categories/${encodeURIComponent(key)}`, {
        method: "PATCH",
        body: { limit: raw === "" ? null : Number(raw) || 0 },
      });
      toast.success(t.saved);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetLesson(key) {
    try {
      await api(`lessons/${encodeURIComponent(key)}`, { method: "DELETE" });
      toast.success(t.forgotten);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetNote(id) {
    try {
      await api(`notes/${encodeURIComponent(id)}`, { method: "DELETE" });
      toast.success(t.forgotten);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  if (loading && !settings) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.settings} />
        <Panel>
          <SkeletonRows rows={6} />
        </Panel>
      </div>
    );
  }

  if (error && !settings) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.settings} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const data = settings || {};
  const accounts = data.accounts || [];
  const categories = data.categories || [];
  const lessons = learned?.lessons || [];
  const notes = learned?.notes || [];

  return (
    <div className="space-y-2">
      <PageHeader title={t.nav.settings} subtitle={t.navDesc.settings} />

      <SettingsRow title={t.language} description={t.languageDesc}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <Segmented
            value={lang}
            onChange={setLang}
            items={[
              { value: "ar", label: t.arabic },
              { value: "en", label: t.english },
            ]}
          />
        </div>
      </SettingsRow>

      <SettingsRow title={t.themeLabel} description={t.themeDesc}>
        <Segmented
          value={theme}
          onChange={setTheme}
          items={[
            { value: "dark", label: t.themeDark },
            { value: "light", label: t.themeLight },
            { value: "system", label: t.themeSystem },
          ]}
        />
      </SettingsRow>

      <SettingsRow title={t.incomeUi.modeTitle} description={t.incomeUi.modeDesc}>
        <div className="space-y-4">
          <Segmented
            value={data.budget_mode || "monthly"}
            onChange={(mode) => saveGeneral({ budget_mode: mode })}
            items={[
              { value: "monthly", label: t.incomeUi.monthly },
              { value: "income", label: t.incomeUi.income },
            ]}
          />

          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveGeneral({ budget: Number(budget) || 0 });
            }}
            className="pt-3 border-t border-rule flex flex-wrap items-end gap-3"
          >
            <Field label={`${t.freeBudget} (${t.egp})`} className="flex-1 min-w-[180px]">
              <Input
                type="number"
                step="0.01"
                inputMode="decimal"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="num"
              />
            </Field>
            <Button type="submit" variant="primary" disabled={savingBudget}>
              {savingBudget ? t.saving : t.save}
            </Button>
          </form>
        </div>
      </SettingsRow>

      <SettingsRow title={t.accounts} description={t.accountsDesc}>
        <div className="space-y-4">
          {accounts.length > 0 && (
            <div className="divide-y divide-rule">
              {accounts.map((acc) => (
                <div key={acc.id} className="py-2.5 flex flex-wrap items-center justify-between gap-3 text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`font-medium ${acc.archived ? "text-faint line-through" : "text-ink"}`}>
                      {tr(acc.name)}
                    </span>
                    <Badge tone="neutral">{t.chatUi.accountTypes[acc.type] || acc.type}</Badge>
                    {acc.is_default && <Badge tone="brand">{t.defaultAccount}</Badge>}
                  </div>
                  <div className="flex items-center gap-2">
                    <MoneyValue pt={acc.balance_pt ?? acc.opening_balance_pt ?? 0} className="font-semibold text-ink" />
                    {!acc.is_default && !acc.archived && (
                      <Button size="xs" variant="ghost" onClick={() => updateAccount(acc.id, { is_default: true })}>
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
              ))}
            </div>
          )}

          <form onSubmit={addAccount} className="pt-3 border-t border-rule grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end">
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
                <span className={`text-sm ${(cat.depth || 1) > 1 ? "text-muted" : "font-medium text-ink"}`}>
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

      <SettingsRow title={t.profile} description={t.profileDesc}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveGeneral({ profile });
          }}
          className="space-y-3"
        >
          <Textarea
            rows={4}
            value={profile}
            onChange={(e) => setProfile(e.target.value)}
            placeholder={t.plannerUi.profileText}
          />
          <div className="flex justify-end">
            <Button type="submit" variant="primary" size="sm">
              {t.save}
            </Button>
          </div>
        </form>
      </SettingsRow>

      <SettingsRow title={t.learned} description={t.learnedDesc}>
        <div className="space-y-4">
          <div>
            <div className="text-xs font-medium text-muted mb-2">{t.learnedLessons}</div>
            {lessons.length > 0 ? (
              <div className="divide-y divide-rule text-xs">
                {lessons.map((les) => (
                  <div key={les.key} className="py-2 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <span className="font-medium text-ink">{tr(les.note || les.was)}</span>
                      <span className="text-faint mx-1.5">→</span>
                      <span className="text-brand">{tr(les.category || les.kind)}</span>
                      <span className="text-faint ms-2 num">
                        ({les.count} {t.learnedTimes})
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => forgetLesson(les.key)}
                      className="text-faint hover:text-negative shrink-0"
                    >
                      {t.forget}
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-faint">{t.learnedEmpty}</p>
            )}
          </div>

          <div className="pt-3 border-t border-rule">
            <div className="text-xs font-medium text-muted mb-2">{t.learnedNotes}</div>
            {notes.length > 0 ? (
              <div className="divide-y divide-rule text-xs">
                {notes.map((n) => (
                  <div key={n.id} className="py-2 flex items-center justify-between gap-3">
                    <span className="text-ink">{tr(n.text)}</span>
                    <button
                      type="button"
                      onClick={() => forgetNote(n.id)}
                      className="text-faint hover:text-negative shrink-0"
                    >
                      {t.forget}
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-faint">{t.noNotes}</p>
            )}
          </div>
        </div>
      </SettingsRow>
    </div>
  );
}
