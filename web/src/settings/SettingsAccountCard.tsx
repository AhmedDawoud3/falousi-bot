import { type FormEvent, useEffect, useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import { Badge, Button, Field, Input } from "@/ui/ui";
import { SettingsRow } from "./SettingsRow";

const HANDLE_RE = /^[a-z0-9_]{3,20}$/;

export function SettingsAccountCard() {
  const { t } = useLanguage();
  const { currentUser, refreshUser } = useCurrentUser();
  const [handle, setHandle] = useState(currentUser?.handle || "");
  const [displayName, setDisplayName] = useState(currentUser?.display_name || "");
  const [saving, setSaving] = useState(false);
  const [tgUrl, setTgUrl] = useState("");
  const [linking, setLinking] = useState(false);

  useEffect(() => {
    setHandle(currentUser?.handle || "");
    setDisplayName(currentUser?.display_name || "");
  }, [currentUser?.handle, currentUser?.display_name]);

  if (!currentUser) return null;
  const isAdmin = currentUser.role === "super_admin";

  async function saveIdentity(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const cleaned = handle.trim().replace(/^@+/, "").toLowerCase();
    if (!HANDLE_RE.test(cleaned)) {
      toast.error(t.authUi.handleInvalid);
      return;
    }
    setSaving(true);
    try {
      await api("me", {
        method: "PATCH",
        body: { handle: cleaned, display_name: displayName.trim() || cleaned },
      });
      await refreshUser();
      toast.success(t.saved);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      toast.error(msg === "handle_taken" ? t.authUi.handleTaken : t.chatUi.failed);
    } finally {
      setSaving(false);
    }
  }

  async function generateTelegramLink() {
    setLinking(true);
    try {
      const res = (await api("me/telegram-link", { method: "POST", body: {} })) as {
        url?: string;
      } | null;
      setTgUrl(res?.url || "");
      if (res?.url && typeof window !== "undefined") {
        window.open(res.url, "_blank", "noopener,noreferrer");
      }
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setLinking(false);
    }
  }

  async function unlinkTelegram() {
    setLinking(true);
    try {
      await api("me/telegram-link", { method: "DELETE" });
      setTgUrl("");
      await refreshUser();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setLinking(false);
    }
  }

  return (
    <SettingsRow title={t.authUi.accountTitle} description={t.authUi.accountDesc}>
      <div className="space-y-4">
        <form onSubmit={saveIdentity} className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <Field label={t.authUi.handleLabel}>
            <Input
              dir="ltr"
              value={handle}
              onChange={(e) => setHandle(e.target.value.replace(/^@+/, "").toLowerCase())}
              placeholder="ahmed"
              className="font-mono"
            />
          </Field>
          <Field label={t.authUi.displayNameLabel}>
            <Input
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder={t.authUi.displayNamePlaceholder}
            />
          </Field>
          <Button type="submit" variant="primary" disabled={saving}>
            {saving ? t.saving : t.save}
          </Button>
        </form>

        <div className="pt-3 border-t border-rule flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {isAdmin ? (
              <Badge tone="brand">{t.authUi.telegramOwnerBound}</Badge>
            ) : currentUser.telegram_linked ? (
              <Badge tone="positive">{t.authUi.telegramConnected}</Badge>
            ) : (
              <Badge tone="neutral">{t.authUi.telegramNotConnected}</Badge>
            )}
            <span dir="ltr" className="text-muted num">
              {t.authUi.aiUsageLabel(
                Number(currentUser.ai_used_usd || 0).toFixed(2),
                currentUser.ai_cap_usd != null ? Number(currentUser.ai_cap_usd).toFixed(2) : null,
              )}
            </span>
          </div>

          {!isAdmin && (
            <div className="flex flex-wrap items-center gap-2">
              {tgUrl && (
                <a
                  href={tgUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="h-8 px-3 rounded-control bg-primary text-on-primary text-xs font-medium inline-flex items-center pressable"
                >
                  {t.authUi.openTelegramLink}
                </a>
              )}
              <Button
                variant="secondary"
                size="sm"
                disabled={linking}
                onClick={generateTelegramLink}
              >
                {t.authUi.connectTelegram}
              </Button>
              {currentUser.telegram_linked && (
                <Button variant="danger" size="sm" disabled={linking} onClick={unlinkTelegram}>
                  {t.authUi.unlinkTelegram}
                </Button>
              )}
            </div>
          )}
        </div>
      </div>
    </SettingsRow>
  );
}
