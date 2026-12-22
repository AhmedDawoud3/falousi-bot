import { type FormEvent, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "@/api/api";
import { useLanguage } from "@/i18n";
import type { UserProfile } from "@/types/domain";
import { Badge, Button, ErrorBlock, Field, Input, PageHeader, Panel, SkeletonRows } from "@/ui/ui";

interface AdminUserRow extends UserProfile {
  id: string;
  ai_used_usd?: number | null;
  ai_cap_usd?: number | null;
}

interface AdminUsersResponse {
  users?: AdminUserRow[];
  global_ai_used_usd?: number | null;
  global_ai_cap_usd?: number | null;
}

interface UserRowProps {
  row: AdminUserRow;
  onPatch: (userId: string, body: Record<string, unknown>) => Promise<void>;
  onRevoke: (userId: string) => Promise<void>;
}

function UserRow({ row, onPatch, onRevoke }: UserRowProps) {
  const { t } = useLanguage();
  const isAdmin = row.role === "super_admin";
  const [capInput, setCapInput] = useState(row.ai_cap_usd != null ? String(row.ai_cap_usd) : "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setCapInput(row.ai_cap_usd != null ? String(row.ai_cap_usd) : "");
  }, [row.ai_cap_usd]);

  const statusTone =
    row.status === "active" ? "positive" : row.status === "invited" ? "warning" : "negative";
  const statusLabel =
    row.status === "active"
      ? t.adminUi.statusActive
      : row.status === "invited"
        ? t.adminUi.statusInvited
        : t.adminUi.statusSuspended;

  async function saveCap(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try {
      await onPatch(row.id, { ai_cap_usd: Number(capInput) || 0 });
    } finally {
      setBusy(false);
    }
  }

  async function toggleStatus() {
    setBusy(true);
    try {
      await onPatch(row.id, {
        status: row.status === "suspended" ? "active" : "suspended",
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
      <div className="min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-ink">
            {row.display_name || row.handle || row.email}
          </span>
          {row.handle && (
            <span dir="ltr" className="text-xs font-mono text-brand">
              @{row.handle}
            </span>
          )}
          {isAdmin ? (
            <Badge tone="brand">{t.adminUi.roleAdmin}</Badge>
          ) : (
            <Badge tone={statusTone}>{statusLabel}</Badge>
          )}
          {row.telegram_linked && <Badge tone="neutral">Telegram</Badge>}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          {row.email && <span dir="ltr">{row.email}</span>}
          <span dir="ltr" className="num">
            AI: ${Number(row.ai_used_usd || 0).toFixed(2)}
            {row.ai_cap_usd != null ? ` / $${Number(row.ai_cap_usd).toFixed(2)}` : ""}
          </span>
        </div>
      </div>

      {!isAdmin && (
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <form onSubmit={saveCap} className="flex items-center gap-1.5">
            <Input
              dir="ltr"
              type="number"
              step="0.5"
              min="0"
              value={capInput}
              onChange={(e) => setCapInput(e.target.value)}
              className="w-20 h-8 text-xs num"
              aria-label={t.adminUi.aiCapLabel}
            />
            <Button type="submit" variant="secondary" size="sm" disabled={busy}>
              {t.save}
            </Button>
          </form>

          {row.status === "invited" ? (
            <Button variant="danger" size="sm" disabled={busy} onClick={() => onRevoke(row.id)}>
              {t.adminUi.revoke}
            </Button>
          ) : (
            <Button
              variant={row.status === "suspended" ? "primary" : "secondary"}
              size="sm"
              disabled={busy}
              onClick={toggleStatus}
            >
              {row.status === "suspended" ? t.adminUi.reactivate : t.adminUi.suspend}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

export function AdminScreen() {
  const { t } = useLanguage();
  const [data, setData] = useState<AdminUsersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [email, setEmail] = useState("");
  const [aiCap, setAiCap] = useState("5");
  const [autoFriend, setAutoFriend] = useState(true);
  const [inviting, setInviting] = useState(false);

  const load = useCallback(async () => {
    try {
      setError("");
      const res = (await api("admin/users")) as AdminUsersResponse | null;
      setData(res);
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

  async function sendInvite(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!email.trim()) return;
    setInviting(true);
    try {
      await api("admin/invites", {
        method: "POST",
        body: {
          email: email.trim(),
          ai_cap_usd: Number(aiCap) || 5,
          auto_friend: autoFriend,
        },
      });
      setEmail("");
      toast.success(t.adminUi.inviteSent);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setInviting(false);
    }
  }

  async function patchUser(userId: string, body: Record<string, unknown>) {
    try {
      await api(`admin/users/${encodeURIComponent(userId)}`, { method: "PATCH", body });
      toast.success(t.adminUi.userUpdated);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function revokeInvite(userId: string) {
    try {
      await api(`admin/invites/${encodeURIComponent(userId)}`, { method: "DELETE" });
      toast.success(t.adminUi.inviteRevoked);
      load();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  if (loading && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.admin} subtitle={t.navDesc.admin} />
        <Panel>
          <SkeletonRows rows={4} />
        </Panel>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="space-y-5">
        <PageHeader title={t.nav.admin} subtitle={t.navDesc.admin} />
        <ErrorBlock message={error} onRetry={load} />
      </div>
    );
  }

  const users = data?.users || [];
  const activeCount = users.filter((u) => u.status === "active").length;
  const invitedCount = users.filter((u) => u.status === "invited").length;

  return (
    <div className="space-y-5">
      <PageHeader title={t.nav.admin} subtitle={t.navDesc.admin} />

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <Panel className="p-4">
          <div className="text-xs text-muted">{t.adminUi.activeUsers}</div>
          <div className="text-xl font-bold text-ink num mt-1">{activeCount}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-xs text-muted">{t.adminUi.pendingInvites}</div>
          <div className="text-xl font-bold text-ink num mt-1">{invitedCount}</div>
        </Panel>
        <Panel className="p-4">
          <div className="text-xs text-muted">{t.adminUi.globalAiSpend}</div>
          <div dir="ltr" className="text-xl font-bold text-ink num mt-1 text-start">
            ${Number(data?.global_ai_used_usd || 0).toFixed(2)} / $
            {Number(data?.global_ai_cap_usd || 75).toFixed(0)}
          </div>
        </Panel>
      </div>

      <Panel className="p-4 sm:p-5 space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-ink">{t.adminUi.inviteTitle}</h2>
          <p className="text-xs text-muted mt-0.5">{t.adminUi.inviteDesc}</p>
        </div>

        <form onSubmit={sendInvite} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label={t.adminUi.emailLabel} className="sm:col-span-2">
              <Input
                dir="ltr"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="friend@example.com"
              />
            </Field>
            <Field label={t.adminUi.aiCapLabel}>
              <Input
                dir="ltr"
                type="number"
                step="0.5"
                min="0"
                value={aiCap}
                onChange={(e) => setAiCap(e.target.value)}
                className="num"
              />
            </Field>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="inline-flex items-center gap-2 text-xs text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={autoFriend}
                onChange={(e) => setAutoFriend(e.target.checked)}
                className="rounded border-control"
              />
              <span>{t.adminUi.autoFriendLabel}</span>
            </label>

            <Button type="submit" variant="primary" disabled={inviting}>
              {inviting ? t.sending : t.adminUi.sendInvite}
            </Button>
          </div>
        </form>
      </Panel>

      <Panel className="p-4 sm:p-5">
        <h2 className="text-sm font-semibold text-ink mb-2">{t.adminUi.usersTitle}</h2>
        <div className="divide-y divide-rule">
          {users.map((u) => (
            <UserRow key={u.id} row={u} onPatch={patchUser} onRevoke={revokeInvite} />
          ))}
        </div>
      </Panel>
    </div>
  );
}
