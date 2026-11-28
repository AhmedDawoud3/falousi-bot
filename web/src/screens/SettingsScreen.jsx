import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { IconAlertTriangle, IconDownload, IconPlus, IconSend, IconTrash } from "../components/Icons.jsx";

const MerchantRulesPanel = lazy(() =>
  import("../components/MerchantRulesPanel.jsx").then((m) => ({ default: m.MerchantRulesPanel })),
);
const CategoryRulesPanel = lazy(() =>
  import("../components/CategoryRulesPanel.jsx").then((m) => ({ default: m.CategoryRulesPanel })),
);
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
  Sheet,
  SkeletonRows,
  Textarea,
} from "../components/ui.jsx";
import { api, onDataChanged } from "../lib/api.js";
import { getDataMode, mockApiResponse } from "../lib/fixtures.js";
import { useLanguage } from "../lib/i18n.jsx";
import { fromEgpInput } from "../lib/money.js";

function SettingsRow({ title, description, panelClassName = "", children }) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 lg:gap-8 py-6 border-b border-rule last:border-b-0 items-start">
      <div className="lg:col-span-5 space-y-1">
        <h2 className="text-[15px] font-semibold text-ink">{title}</h2>
        {description && <p className="text-[13px] text-muted leading-relaxed">{description}</p>}
      </div>
      <div className="lg:col-span-7 min-w-0">
        <Panel className={panelClassName}>{children}</Panel>
      </div>
    </div>
  );
}

export function SettingsScreen({ onNavigate }) {
  const { lang, setLang, theme, setTheme, t, tr } = useLanguage();
  const [settings, setSettings] = useState(null);
  const [learned, setLearned] = useState({ lessons: [], notes: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [budget, setBudget] = useState("");
  const [poolOpening, setPoolOpening] = useState("");
  const [profile, setProfile] = useState("");
  const [newAccount, setNewAccount] = useState({ name: "", type: "bank", balance: "" });
  const [editingAcc, setEditingAcc] = useState(null);
  const [savingAccId, setSavingAccId] = useState("");
  const [catLimits, setCatLimits] = useState({});
  const [savingBudget, setSavingBudget] = useState(false);
  const [savingPool, setSavingPool] = useState(false);
  const [nukeOpen, setNukeOpen] = useState(false);
  const [nukeConfirm, setNukeConfirm] = useState("");
  const [nuking, setNuking] = useState(false);
  const [sendingBackup, setSendingBackup] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const [s, l] = await Promise.all([api("settings"), api("learned").catch(() => ({ lessons: [], notes: [] }))]);
      setSettings(s);
      setLearned(l || { lessons: [], notes: [] });
      setBudget(fromEgpInput(s?.budget_pt));
      setPoolOpening(s?.pool_opening_pt != null ? String(s.pool_opening_pt / 100) : "");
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
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingBudget(false);
    }
  }

  async function savePoolOpening(e) {
    e.preventDefault();
    setSavingPool(true);
    try {
      await api("pool/start", { method: "PUT", body: { amount: Number(poolOpening) || 0 } });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingPool(false);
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
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function updateAccount(id, body) {
    try {
      await api(`accounts/${encodeURIComponent(id)}`, { method: "PATCH", body });
      load();
      return true;
    } catch {
      toast.error(t.chatUi.failed);
      return false;
    }
  }

  function startEditAccount(acc) {
    setEditingAcc({
      id: acc.id,
      name: acc.name || "",
      openingBalance: acc.opening_balance_pt != null ? String(acc.opening_balance_pt / 100) : "0",
    });
  }

  async function saveEditAccount(e) {
    e.preventDefault();
    if (!editingAcc) return;
    const trimmedName = editingAcc.name.trim();
    const rawBal = String(editingAcc.openingBalance ?? "").trim();
    const parsedBal = rawBal === "" ? 0 : Number(rawBal);
    if (!trimmedName || !Number.isFinite(parsedBal) || parsedBal < 0) return;
    setSavingAccId(editingAcc.id);
    try {
      const ok = await updateAccount(editingAcc.id, {
        name: trimmedName,
        opening_balance: parsedBal,
      });
      if (ok) setEditingAcc(null);
    } finally {
      setSavingAccId("");
    }
  }

  async function saveCategoryLimit(key) {
    try {
      const raw = catLimits[key];
      await api(`categories/${encodeURIComponent(key)}`, {
        method: "PATCH",
        body: { limit: raw === "" ? null : Number(raw) || 0 },
      });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetLesson(key) {
    try {
      await api(`lessons/${encodeURIComponent(key)}`, { method: "DELETE" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetNote(id) {
    try {
      await api(`notes/${encodeURIComponent(id)}`, { method: "DELETE" });
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  function handleBackupClick(e) {
    const mode = getDataMode();
    if (!mode) return;
    e.preventDefault();
    const snapshot = mockApiResponse(mode, "backup");
    const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `falousi-backup-demo.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function sendBackupNow() {
    if (sendingBackup) return;
    setSendingBackup(true);
    try {
      await api("backup/send", { method: "POST" });
      toast.success(t.backupUi.sent);
    } catch {
      toast.error(t.backupUi.failed);
    } finally {
      setSendingBackup(false);
    }
  }

  async function executeNuke(e) {
    e.preventDefault();
    if (nukeConfirm.trim().toUpperCase() !== "RESET" || nuking) return;
    setNuking(true);
    try {
      await api("reset", { method: "POST", body: { confirm: "RESET" } });
      if (typeof localStorage !== "undefined") {
        localStorage.removeItem("falousi.tr.ar");
        localStorage.removeItem("falousi.tr.en");
        localStorage.removeItem("falousi.charts.prefs");
      }
      setNukeOpen(false);
      setNukeConfirm("");
      toast.success(t.nukeUi.done);
      await load();
    } catch {
      toast.error(t.nukeUi.failed);
    } finally {
      setNuking(false);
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

      <SettingsRow title={t.smsUi.notifyTitle} description={t.smsUi.notifyDesc}>
        <Segmented
          value={data.sms_notify || "all"}
          onChange={(mode) => saveGeneral({ sms_notify: mode })}
          items={[
            { value: "all", label: t.smsUi.notifyAll },
            { value: "confirm", label: t.smsUi.notifyConfirm },
            { value: "off", label: t.smsUi.notifyOff },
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

          {data.budget_mode === "income" ? (
            <form onSubmit={savePoolOpening} className="pt-3 border-t border-rule space-y-3">
              {data.pool_start && (
                <div className="flex items-center gap-2 text-xs text-muted">
                  <Badge tone="neutral">{t.incomeUi.poolSince(data.pool_start)}</Badge>
                </div>
              )}
              <div className="flex flex-wrap items-end gap-3">
                <Field label={`${t.incomeUi.startingBalance} (${t.egp})`} className="flex-1 min-w-[180px]">
                  <Input
                    type="number"
                    step="0.01"
                    min="0"
                    inputMode="decimal"
                    value={poolOpening}
                    onChange={(e) => setPoolOpening(e.target.value)}
                    className="num"
                  />
                </Field>
                <Button type="submit" variant="primary" disabled={savingPool}>
                  {savingPool ? t.saving : t.incomeUi.saveStartingBalance}
                </Button>
              </div>
            </form>
          ) : (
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
          )}

          {onNavigate && (
            <button
              type="button"
              onClick={() => onNavigate("planner")}
              className="text-xs font-medium text-brand hover:underline"
            >
              {t.plannerUi.openCalculator}
            </button>
          )}
        </div>
      </SettingsRow>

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
                          <span className={`font-medium ${acc.archived ? "text-faint line-through" : "text-ink"}`}>
                            {tr(acc.name)}
                          </span>
                          <Badge tone="neutral">{t.chatUi.accountTypes[acc.type] || acc.type}</Badge>
                          {acc.is_default && <Badge tone="brand">{t.defaultAccount}</Badge>}
                        </div>
                        {!isEditing && acc.type !== "investment" && (acc.opening_balance_pt || 0) > 0 && (
                          <div className="text-[11px] text-faint mt-0.5 flex items-center gap-1">
                            <span>{t.openingBalance}:</span>
                            <MoneyValue pt={acc.opening_balance_pt} className="text-muted font-normal" />
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        {acc.type === "investment" && acc.has_valuation === false ? (
                          <span className="text-xs text-faint">—</span>
                        ) : (
                          <MoneyValue pt={acc.value_pt ?? acc.balance_pt ?? acc.opening_balance_pt ?? 0} className="font-semibold text-ink" />
                        )}
                        <Button
                          size="xs"
                          variant="ghost"
                          onClick={() => (isEditing ? setEditingAcc(null) : startEditAccount(acc))}
                        >
                          {isEditing ? t.cancel : t.edit}
                        </Button>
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
                              onChange={(e) => setEditingAcc((cur) => cur && { ...cur, name: e.target.value })}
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
                                setEditingAcc((cur) => cur && { ...cur, openingBalance: e.target.value })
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

      <SettingsRow title={t.categoriesUi.rulesUi.title} description={t.categoriesUi.rulesUi.desc}>
        <Suspense fallback={<p className="text-xs text-faint">…</p>}>
          <CategoryRulesPanel showGuardrails />
        </Suspense>
      </SettingsRow>

      <SettingsRow title={t.merchantRulesUi.title} description={t.merchantRulesUi.desc}>
        <Suspense fallback={<p className="text-xs text-faint">…</p>}>
          <MerchantRulesPanel />
        </Suspense>
      </SettingsRow>

      <SettingsRow title={t.backupUi.title} description={t.backupUi.desc}>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="secondary" onClick={sendBackupNow} disabled={sendingBackup}>
            <IconSend className="w-4 h-4" />
            <span>{sendingBackup ? t.backupUi.sending : t.backupUi.sendNow}</span>
          </Button>
          <a
            href="/api/backup"
            download
            onClick={handleBackupClick}
            className="inline-flex items-center gap-1.5 h-9 px-3 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised pressable"
          >
            <IconDownload className="w-4 h-4" />
            <span>{t.backupUi.download}</span>
          </a>
        </div>
      </SettingsRow>

      <SettingsRow
        title={t.nukeUi.title}
        description={t.nukeUi.desc}
        panelClassName="border-negative/35"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-2.5 min-w-0">
            <IconAlertTriangle className="w-4 h-4 text-negative shrink-0 mt-0.5" />
            <p className="text-xs text-muted leading-relaxed">{t.nukeUi.warning}</p>
          </div>
          <Button
            variant="danger"
            onClick={() => {
              setNukeConfirm("");
              setNukeOpen(true);
            }}
            className="w-full sm:w-auto shrink-0"
          >
            <IconTrash className="w-4 h-4" />
            <span>{t.nukeUi.button}</span>
          </Button>
        </div>
      </SettingsRow>

      <Sheet
        open={nukeOpen}
        onClose={() => !nuking && setNukeOpen(false)}
        title={t.nukeUi.modalTitle}
        subtitle={t.nukeUi.modalSubtitle}
        footer={
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <Button variant="secondary" onClick={() => setNukeOpen(false)} disabled={nuking} className="w-full sm:w-auto">
              {t.cancel}
            </Button>
            <Button
              type="submit"
              form="nuke-reset-form"
              variant="danger"
              disabled={nuking || nukeConfirm.trim().toUpperCase() !== "RESET"}
              className="w-full sm:w-auto"
            >
              <IconTrash className="w-4 h-4" />
              <span>{nuking ? t.nukeUi.wiping : t.nukeUi.execute}</span>
            </Button>
          </div>
        }
      >
        <form id="nuke-reset-form" onSubmit={executeNuke} className="space-y-4">
          <div className="rounded-control border border-negative/30 bg-negative-soft/60 p-3.5 flex items-start gap-2.5">
            <IconAlertTriangle className="w-4 h-4 text-negative-ink shrink-0 mt-0.5" />
            <p className="text-xs text-negative-ink leading-relaxed">{t.nukeUi.warning}</p>
          </div>

          <div className="rounded-control border border-border bg-raised/50 p-3.5 flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-muted">{t.nukeUi.backupHint}</span>
            <a
              href="/api/backup"
              download
              onClick={handleBackupClick}
              className="inline-flex items-center gap-1.5 h-8 px-3 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised pressable"
            >
              <IconDownload className="w-3.5 h-3.5" />
              <span>{t.nukeUi.downloadBackup}</span>
            </a>
          </div>

          <Field
            label={
              <span>
                {t.nukeUi.confirmLabel}{" "}
                <code dir="ltr" className="font-mono text-xs px-1.5 py-0.5 rounded bg-raised border border-border text-ink">
                  RESET
                </code>
              </span>
            }
          >
            <Input
              dir="ltr"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              value={nukeConfirm}
              onChange={(e) => setNukeConfirm(e.target.value)}
              placeholder={t.nukeUi.confirmPlaceholder}
              className="font-mono tracking-wider uppercase text-base sm:text-sm"
            />
          </Field>
        </form>
      </Sheet>
    </div>
  );
}
