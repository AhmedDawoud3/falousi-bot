import {
  type FormEvent,
  lazy,
  type MouseEvent,
  Suspense,
  useCallback,
  useEffect,
  useState,
} from "react";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged } from "@/api/api";
import { getDataMode } from "@/api/dataMode";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import type { TabId } from "@/types/domain";
import { fromEgpInput } from "@/ui/money";
import {
  Badge,
  Button,
  ErrorBlock,
  Field,
  Input,
  PageHeader,
  Panel,
  Segmented,
  SkeletonRows,
} from "@/ui/ui";
import {
  type EditingAccount,
  type NewAccountDraft,
  type SettingsAccount,
  SettingsAccountsLimits,
  type SettingsCategory,
} from "./SettingsAccountsLimits";
import { SettingsRow } from "./SettingsRow";
import { type LearnedLesson, type LearnedNote, SettingsSystemRows } from "./SettingsSystemRows";

const SettingsAccountCard = lazy(() =>
  import("./SettingsAccountCard").then((m) => ({ default: m.SettingsAccountCard })),
);
const SettingsSmsKeyCard = lazy(() =>
  import("./SettingsSmsKeyCard").then((m) => ({ default: m.SettingsSmsKeyCard })),
);

const SETTINGS_INVALIDATE_TAGS = ["settings", "categories", "learned", "home", "restore"];

interface SettingsData {
  budget_pt?: number | null;
  pool_opening_pt?: number | null;
  pool_start?: string;
  budget_mode?: string;
  sms_notify?: string;
  profile?: string;
  accounts?: SettingsAccount[];
  categories?: SettingsCategory[];
}

interface LearnedData {
  lessons?: LearnedLesson[];
  notes?: LearnedNote[];
}

export interface SettingsScreenProps {
  onNavigate?: (tab: TabId) => void;
}

function catLimitsFromSettings(s: SettingsData | null | undefined): Record<string, string> {
  const limits: Record<string, string> = {};
  for (const c of s?.categories || []) {
    limits[c.key] = fromEgpInput(c.limit_pt ?? 0);
  }
  return limits;
}

export function SettingsScreen({ onNavigate }: SettingsScreenProps) {
  const { lang, setLang, theme, setTheme, t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const initialSettings = (getCached("settings")?.data as SettingsData | undefined) || null;
  const initialLearned = (getCached("learned")?.data as LearnedData | undefined) || null;
  const [settings, setSettings] = useState<SettingsData | null>(() => initialSettings);
  const [learned, setLearned] = useState<LearnedData>(
    () => initialLearned || { lessons: [], notes: [] },
  );
  const [loading, setLoading] = useState(() => !initialSettings);
  const [error, setError] = useState("");

  const [budget, setBudget] = useState(() => fromEgpInput(initialSettings?.budget_pt ?? 0));
  const [poolOpening, setPoolOpening] = useState(() =>
    initialSettings?.pool_opening_pt != null ? String(initialSettings.pool_opening_pt / 100) : "",
  );
  const [profile, setProfile] = useState(() => initialSettings?.profile || "");
  const [newAccount, setNewAccount] = useState<NewAccountDraft>({
    name: "",
    type: "bank",
    balance: "",
  });
  const [editingAcc, setEditingAcc] = useState<EditingAccount | null>(null);
  const [savingAccId, setSavingAccId] = useState("");
  const [catLimits, setCatLimits] = useState<Record<string, string>>(() =>
    catLimitsFromSettings(initialSettings),
  );
  const [savingBudget, setSavingBudget] = useState(false);
  const [savingPool, setSavingPool] = useState(false);
  const [nukeOpen, setNukeOpen] = useState(false);
  const [nukeConfirm, setNukeConfirm] = useState("");
  const [nuking, setNuking] = useState(false);
  const [sendingBackup, setSendingBackup] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const [s, l] = (await Promise.all([
        api("settings"),
        api("learned").catch(() => ({ lessons: [], notes: [] })),
      ])) as [SettingsData | null, LearnedData | null];
      setSettings(s);
      setLearned(l || { lessons: [], notes: [] });
      setBudget(fromEgpInput(s?.budget_pt ?? 0));
      setPoolOpening(s?.pool_opening_pt != null ? String(s.pool_opening_pt / 100) : "");
      setProfile(s?.profile || "");
      setCatLimits(catLimitsFromSettings(s));
    } catch {
      setError(t.loadFailed);
    } finally {
      setLoading(false);
    }
  }, [t.loadFailed]);

  useEffect(() => {
    load();
    return onDataChanged((e) => {
      if (dataChangedMatches(e, SETTINGS_INVALIDATE_TAGS)) {
        load();
      }
    });
  }, [load]);

  async function saveGeneral(patch: Record<string, unknown>) {
    setSavingBudget(true);
    try {
      await api("settings", { method: "PATCH", body: patch });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingBudget(false);
    }
  }

  async function savePoolOpening(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setSavingPool(true);
    try {
      await api("pool/start", { method: "PUT", body: { amount: Number(poolOpening) || 0 } });
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setSavingPool(false);
    }
  }

  async function addAccount(e: FormEvent<HTMLFormElement>) {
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
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function updateAccount(id: string, body: Record<string, unknown>) {
    try {
      await api(`accounts/${encodeURIComponent(id)}`, { method: "PATCH", body });
      return true;
    } catch {
      toast.error(t.chatUi.failed);
      return false;
    }
  }

  function startEditAccount(acc: SettingsAccount) {
    setEditingAcc({
      id: acc.id,
      name: acc.name || "",
      openingBalance: acc.opening_balance_pt != null ? String(acc.opening_balance_pt / 100) : "0",
    });
  }

  async function saveEditAccount(e: FormEvent<HTMLFormElement>) {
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

  async function saveCategoryLimit(key: string) {
    try {
      const raw = catLimits[key];
      await api(`categories/${encodeURIComponent(key)}`, {
        method: "PATCH",
        body: { limit: raw === "" ? null : Number(raw) || 0 },
      });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetLesson(key: string) {
    try {
      await api(`lessons/${encodeURIComponent(key)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function forgetNote(id: string) {
    try {
      await api(`notes/${encodeURIComponent(id)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleBackupClick(e: MouseEvent<HTMLAnchorElement>) {
    const mode = getDataMode();
    if (!mode) return;
    e.preventDefault();
    const { mockApiResponse } = await import("@/api/fixtures");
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

  async function executeNuke(e: FormEvent<HTMLFormElement>) {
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

  const data: SettingsData = settings || {};
  const accounts = data.accounts || [];
  const categories = data.categories || [];
  const lessons = learned?.lessons || [];
  const notes = learned?.notes || [];

  return (
    <div className="space-y-2">
      <PageHeader title={t.nav.settings} subtitle={t.navDesc.settings} />

      <Suspense fallback={null}>
        <SettingsAccountCard />
      </Suspense>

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

      <Suspense fallback={null}>
        <SettingsSmsKeyCard />
      </Suspense>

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
                <Field
                  label={`${t.incomeUi.startingBalance} (${t.egp})`}
                  className="flex-1 min-w-[180px]"
                >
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

      <SettingsAccountsLimits
        accounts={accounts}
        editingAcc={editingAcc}
        setEditingAcc={setEditingAcc}
        saveEditAccount={saveEditAccount}
        savingAccId={savingAccId}
        startEditAccount={startEditAccount}
        updateAccount={updateAccount}
        addAccount={addAccount}
        newAccount={newAccount}
        setNewAccount={setNewAccount}
        categories={categories}
        catLimits={catLimits}
        setCatLimits={setCatLimits}
        saveCategoryLimit={saveCategoryLimit}
      />

      <SettingsSystemRows
        isSuperAdmin={isSuperAdmin}
        profile={profile}
        setProfile={setProfile}
        saveGeneral={saveGeneral}
        lessons={lessons}
        notes={notes}
        forgetLesson={forgetLesson}
        forgetNote={forgetNote}
        sendBackupNow={sendBackupNow}
        sendingBackup={sendingBackup}
        handleBackupClick={handleBackupClick}
        setNukeConfirm={setNukeConfirm}
        nukeOpen={nukeOpen}
        setNukeOpen={setNukeOpen}
        nukeConfirm={nukeConfirm}
        nuking={nuking}
        executeNuke={executeNuke}
      />
    </div>
  );
}
