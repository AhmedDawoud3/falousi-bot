import { useState } from "react";
import { toast } from "sonner";
import { api } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import { Badge, Button } from "@/ui/ui";
import { SettingsRow } from "./SettingsRow";

export function SettingsSmsKeyCard() {
  const { t } = useLanguage();
  const { currentUser, refreshUser } = useCurrentUser();
  const [freshKey, setFreshKey] = useState("");
  const [endpointUrl, setEndpointUrl] = useState("");
  const [busy, setBusy] = useState(false);

  if (!currentUser) return null;

  const ui = t.smsUi;
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const shownEndpoint = endpointUrl || (origin ? `${origin}/api/inbound/sms` : "/api/inbound/sms");
  const configured = Boolean(currentUser.sms_key_configured || freshKey);

  async function generateKey() {
    setBusy(true);
    try {
      const res = (await api("me/sms-token", { method: "POST", body: {} })) as {
        token?: string;
        endpoint?: string;
      } | null;
      setFreshKey(res?.token || "");
      if (res?.endpoint) setEndpointUrl(res.endpoint);
      await refreshUser();
      toast.success(ui.keyGenerated);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function revokeKey() {
    setBusy(true);
    try {
      await api("me/sms-token", { method: "DELETE" });
      setFreshKey("");
      await refreshUser();
      toast.success(ui.keyRevoked);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function copyValue(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      toast.success(label);
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  return (
    <SettingsRow title={ui.keyTitle} description={ui.keyDesc}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone={configured ? "positive" : "neutral"}>
              {configured ? ui.keyConfigured : ui.keyNotConfigured}
            </Badge>
            {currentUser.sms_key_hint && (
              <span dir="ltr" className="font-mono text-muted">
                {currentUser.sms_key_hint}
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={generateKey}>
              {configured ? ui.keyRotate : ui.keyGenerate}
            </Button>
            {configured && (
              <Button size="sm" variant="danger" disabled={busy} onClick={revokeKey}>
                {ui.keyRevoke}
              </Button>
            )}
          </div>
        </div>

        {freshKey && (
          <div className="rounded-control border border-brand/30 bg-ground p-3 space-y-2">
            <div className="text-xs font-medium text-ink">{ui.keyOnceNotice}</div>
            <div className="flex flex-wrap items-center gap-2">
              <code
                dir="ltr"
                className="flex-1 min-w-0 px-2.5 py-1.5 rounded-control border border-rule bg-surface text-xs font-mono text-ink break-all select-all"
              >
                {freshKey}
              </code>
              <Button size="xs" variant="primary" onClick={() => copyValue(freshKey, ui.keyCopied)}>
                {ui.keyCopy}
              </Button>
            </div>
          </div>
        )}

        <div className="rounded-control border border-rule bg-raised/60 p-3 space-y-1.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-faint">{ui.keyEndpointLabel}</span>
            <button
              type="button"
              onClick={() => copyValue(shownEndpoint, ui.keyEndpointCopied)}
              dir="ltr"
              className="font-mono text-ink hover:text-brand underline decoration-dotted break-all text-start"
            >
              POST {shownEndpoint}
            </button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-faint">{ui.keyHeaderLabel}</span>
            <code dir="ltr" className="font-mono text-ink">
              X-SMS-Secret: &lt;key&gt;
            </code>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-faint">{ui.keyBodyLabel}</span>
            <code dir="ltr" className="font-mono text-ink">
              {'{"text": "<bank SMS>"}'}
            </code>
          </div>
        </div>
      </div>
    </SettingsRow>
  );
}
