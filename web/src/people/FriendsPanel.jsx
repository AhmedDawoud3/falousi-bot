import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { api, onDataChanged } from "../api/api.js";
import { useLanguage } from "../i18n/index.jsx";
import { Badge, Button, EmptyState, Input, Panel, PanelHeader } from "../ui/ui.jsx";

function friendErrorMessage(err, fui, fallback) {
  const code = String(err?.data?.error || err?.message || "");
  if (code === "not_found" || err?.status === 404) return fui.userNotFound;
  if (code === "already_friends") return fui.alreadyFriends;
  if (code === "already_requested") return fui.alreadyRequested;
  if (code === "self_friend") return fui.selfFriend;
  if (code === "handle") return fui.invalidHandle;
  return fallback;
}

export function FriendsPanel({ onChanged }) {
  const { t } = useLanguage();
  const fui = t.friendsUi;
  const [data, setData] = useState({ friends: [], incoming: [], outgoing: [] });
  const [handleInput, setHandleInput] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await api("friends");
      if (res) {
        setData({
          friends: res.friends || [],
          incoming: res.incoming || [],
          outgoing: res.outgoing || [],
        });
      }
    } catch {
      // Initial People screen handles connection/load errors cleanly.
    }
  }, []);

  useEffect(() => {
    load();
    return onDataChanged(load);
  }, [load]);

  async function sendRequest(e) {
    e.preventDefault();
    const clean = handleInput.trim();
    if (!clean || busy) return;
    setBusy(true);
    try {
      await api("friends/request", { method: "POST", body: { handle: clean } });
      setHandleInput("");
      toast.success(fui.requestSent);
      await load();
      onChanged?.();
    } catch (err) {
      toast.error(friendErrorMessage(err, fui, t.chatUi.failed));
    } finally {
      setBusy(false);
    }
  }

  async function respond(fromUid, action) {
    setBusy(true);
    try {
      await api(`friends/requests/${encodeURIComponent(fromUid)}/${action}`, { method: "POST" });
      await load();
      onChanged?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  async function removeFriend(friendId) {
    setBusy(true);
    try {
      await api(`friends/${encodeURIComponent(friendId)}`, { method: "DELETE" });
      toast.success(fui.removed);
      await load();
      onChanged?.();
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusy(false);
    }
  }

  const { friends, incoming, outgoing } = data;

  return (
    <Panel className="space-y-4">
      <PanelHeader title={fui.title} subtitle={fui.subtitle} />

      <form onSubmit={sendRequest} className="flex flex-wrap sm:flex-nowrap items-center gap-2">
        <Input
          value={handleInput}
          onChange={(e) => setHandleInput(e.target.value)}
          placeholder={fui.addPlaceholder}
          dir="ltr"
          disabled={busy}
          className="flex-1 min-w-0"
        />
        <Button type="submit" size="sm" variant="primary" disabled={busy || !handleInput.trim()}>
          {fui.sendRequest}
        </Button>
      </form>

      {incoming.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-rule">
          <div className="text-xs font-semibold text-muted">{fui.incomingTitle}</div>
          <div className="divide-y divide-rule">
            {incoming.map((req) => (
              <div
                key={req.from_user_id}
                className="py-2 flex flex-wrap items-center justify-between gap-2"
              >
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-ink">
                    {req.from_display_name || req.from_handle}
                  </span>
                  {req.from_handle && (
                    <Badge tone="brand">
                      <span dir="ltr">@{req.from_handle}</span>
                    </Badge>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="xs"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => respond(req.from_user_id, "reject")}
                  >
                    {fui.decline}
                  </Button>
                  <Button
                    size="xs"
                    variant="primary"
                    disabled={busy}
                    onClick={() => respond(req.from_user_id, "accept")}
                  >
                    {fui.accept}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {outgoing.length > 0 && (
        <div className="space-y-2 pt-2 border-t border-rule">
          <div className="text-xs font-semibold text-muted">{fui.outgoingTitle}</div>
          <div className="flex flex-wrap gap-2">
            {outgoing.map((req) => (
              <Badge key={req.to_user_id} tone="neutral">
                <span dir="ltr">@{req.to_handle || req.to_display_name}</span>
              </Badge>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-2 pt-2 border-t border-rule">
        <div className="text-xs font-semibold text-muted">{fui.connectedTitle}</div>
        {friends.length === 0 ? (
          <EmptyState message={fui.noFriends} />
        ) : (
          <div className="divide-y divide-rule">
            {friends.map((fr) => (
              <div
                key={fr.friend_id}
                className="py-2.5 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-sm font-medium text-ink">
                    {fr.display_name || fr.handle}
                  </span>
                  {fr.handle && (
                    <Badge tone="brand">
                      <span dir="ltr">@{fr.handle}</span>
                    </Badge>
                  )}
                </div>
                <Button
                  size="xs"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => removeFriend(fr.friend_id)}
                >
                  {fui.remove}
                </Button>
              </div>
            ))}
          </div>
        )}
      </div>
    </Panel>
  );
}
