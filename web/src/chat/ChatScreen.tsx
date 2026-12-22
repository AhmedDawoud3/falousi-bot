import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, dataChangedMatches, getCached, onDataChanged, openTrace } from "@/api/api";
import { useCurrentUser } from "@/auth/AuthContext";
import { useLanguage } from "@/i18n";
import type { Proposal } from "@/types/domain";
import { IconPlus, IconSend, IconTrash } from "@/ui/Icons";
import {
  Badge,
  Button,
  ErrorBlock,
  PageHeader,
  Panel,
  ProposalDetails,
  SkeletonRows,
} from "@/ui/ui";

const CHAT_INVALIDATE_TAGS = ["chat", "threads", "inbox"];

interface ThreadItem {
  id: string;
  title?: string;
}

interface ChatProposal extends Proposal {
  reason?: string;
}

interface ChatMessage {
  id: string;
  role: string;
  text: string;
  source?: string;
  run_id?: string;
  changes?: number;
  undone?: boolean;
  trace?: string;
  proposals?: ChatProposal[];
}

interface ThreadsResponse {
  threads?: ThreadItem[];
}

interface ChatResponse {
  title?: string;
  summarized_through?: string | boolean;
  messages?: ChatMessage[];
}

export function ChatScreen() {
  const { t, tr } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const initialThreads = (getCached<ThreadsResponse>("threads")?.data ||
    null) as ThreadsResponse | null;
  const initialChat = (getCached<ChatResponse>("chat?thread=quick")?.data ||
    null) as ChatResponse | null;
  const [threads, setThreads] = useState<ThreadItem[]>(() => initialThreads?.threads || []);
  const [threadId, setThreadId] = useState("quick");
  const [chatData, setChatData] = useState<ChatResponse>(() => initialChat || { messages: [] });
  const [loading, setLoading] = useState(() => !initialChat);
  const [error, setError] = useState("");
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [slowNotice, setSlowNotice] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameText, setRenameText] = useState("");
  const [confirmAction, setConfirmAction] = useState<"" | "delete" | "clear">("");

  const listEndRef = useRef<HTMLDivElement | null>(null);

  const loadThreadsAndMessages = useCallback(
    async (targetThread = threadId) => {
      try {
        setError("");
        const [thRes, chRes] = await Promise.all([
          api<ThreadsResponse>("threads"),
          api<ChatResponse>(`chat?thread=${encodeURIComponent(targetThread)}`),
        ]);
        setThreads(thRes?.threads || [{ id: "quick", title: "" }]);
        setChatData(chRes || { messages: [] });
      } catch {
        setError(t.loadFailed);
      } finally {
        setLoading(false);
      }
    },
    [threadId, t.loadFailed],
  );

  useEffect(() => {
    loadThreadsAndMessages(threadId);
    return onDataChanged((e) => {
      if (dataChangedMatches(e, CHAT_INVALIDATE_TAGS)) {
        loadThreadsAndMessages(threadId);
      }
    });
  }, [loadThreadsAndMessages, threadId]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll into view when message count changes
  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chatData?.messages?.length]);

  async function send(textToSend: string) {
    const clean = String(textToSend || "").trim();
    if (!clean || sending) return;
    setSending(true);
    setSlowNotice(false);
    setInput("");

    // Optimistic append
    const optimistic: ChatMessage = {
      id: `tmp-${Date.now()}`,
      role: "user",
      text: clean,
      proposals: [],
    };
    setChatData((prev) => ({
      ...prev,
      messages: [...(prev?.messages || []), optimistic],
    }));

    const t30 = setTimeout(() => {
      setSlowNotice(true);
      loadThreadsAndMessages(threadId);
    }, 30000);
    const t90 = setTimeout(() => loadThreadsAndMessages(threadId), 90000);

    try {
      await api("chat", {
        method: "POST",
        body: { text: clean, thread: threadId },
      });
    } catch {
      toast.error(t.chatUi.failed);
      await loadThreadsAndMessages(threadId);
    } finally {
      clearTimeout(t30);
      clearTimeout(t90);
      setSending(false);
      setSlowNotice(false);
    }
  }

  async function createThread() {
    try {
      const res = await api<{ id?: string }>("threads", { method: "POST", body: {} });
      if (res?.id) {
        setConfirmAction("");
        setThreadId(res.id);
      }
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function submitRename(e: FormEvent) {
    e.preventDefault();
    if (!renameText.trim() || threadId === "quick") return;
    try {
      await api(`threads/${encodeURIComponent(threadId)}`, {
        method: "PATCH",
        body: { title: renameText.trim() },
      });
      setRenaming(false);
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function deleteCurrentThread() {
    if (threadId === "quick") return;
    setConfirmAction("");
    try {
      await api(`threads/${encodeURIComponent(threadId)}`, { method: "DELETE" });
      setThreadId("quick");
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function startOver() {
    setConfirmAction("");
    try {
      await api(`chat?thread=${encodeURIComponent(threadId)}`, { method: "DELETE" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleProposal(proposalId: string, action: "approve" | "reject") {
    try {
      await api(`proposals/${encodeURIComponent(proposalId)}/${action}`, { method: "POST" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function handleUndo(runId: string) {
    try {
      await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  const messages = chatData?.messages || [];

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.nav.chat}
        subtitle={t.navDesc.chat}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" onClick={createThread}>
              <IconPlus className="w-4 h-4" />
              <span>{t.chatUi.newThread}</span>
            </Button>
            {threadId !== "quick" && (
              <>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setRenameText(chatData?.title || "");
                    setRenaming((v) => !v);
                  }}
                >
                  {t.chatUi.rename}
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setConfirmAction((cur) => (cur === "delete" ? "" : "delete"))}
                  aria-label={t.chatUi.deleteThread}
                >
                  <IconTrash className="w-4 h-4 text-negative" />
                </Button>
              </>
            )}
            {messages.length > 0 && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setConfirmAction((cur) => (cur === "clear" ? "" : "clear"))}
              >
                {t.chatUi.startOver}
              </Button>
            )}
          </div>
        }
      />

      {confirmAction && (
        <div className="rounded-panel border border-negative/40 bg-negative-soft/40 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs font-medium text-ink">
            {confirmAction === "delete" ? t.chatUi.confirmDeleteThread : t.chatUi.confirmStartOver}
          </p>
          <div className="flex items-center gap-2 shrink-0">
            <Button size="xs" variant="ghost" onClick={() => setConfirmAction("")}>
              {t.cancel}
            </Button>
            <Button
              size="xs"
              variant="danger"
              onClick={confirmAction === "delete" ? deleteCurrentThread : startOver}
            >
              {confirmAction === "delete" ? t.confirmDelete : t.chatUi.startOver}
            </Button>
          </div>
        </div>
      )}

      {/* Thread Selector */}
      {threads.length > 0 && (
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
          {threads.map((th) => {
            const active = th.id === threadId;
            const label = th.id === "quick" ? t.chatUi.quickThread : th.title || t.chatUi.newThread;
            return (
              <button
                key={th.id}
                type="button"
                onClick={() => {
                  setRenaming(false);
                  setConfirmAction("");
                  setThreadId(th.id);
                }}
                className={`h-8 px-3 rounded-control border text-xs font-medium whitespace-nowrap pressable ${
                  active
                    ? "bg-primary text-on-primary border-transparent"
                    : "bg-surface text-muted border-border hover:text-ink"
                }`}
              >
                {label}
              </button>
            );
          })}
        </div>
      )}

      {renaming && threadId !== "quick" && (
        <form onSubmit={submitRename} className="flex items-center gap-2">
          <input
            type="text"
            value={renameText}
            onChange={(e) => setRenameText(e.target.value)}
            placeholder={t.chatUi.renameThread}
            className="h-9 px-3 rounded-control border border-control bg-surface text-sm text-ink flex-1 max-w-xs focus:outline-none focus:border-brand"
            autoFocus
          />
          <Button type="submit" size="sm" variant="primary">
            {t.save}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setRenaming(false)}>
            {t.cancel}
          </Button>
        </form>
      )}

      {error && <ErrorBlock message={error} onRetry={() => loadThreadsAndMessages(threadId)} />}

      <Panel padding="p-0" className="flex flex-col min-h-[420px] max-h-[68dvh]">
        <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4 scroll-contain">
          {loading && messages.length === 0 ? (
            <SkeletonRows rows={4} />
          ) : messages.length === 0 ? (
            <div className="py-8 max-w-lg mx-auto text-center space-y-4">
              <h2 className="text-base font-semibold text-ink">{t.chatUi.introTitle}</h2>
              <p className="text-sm text-muted leading-relaxed">{t.chatUi.intro}</p>
              <div className="flex flex-wrap justify-center gap-2 pt-2">
                {(t.chatUi.starters as string[]).map((promptText, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => send(promptText)}
                    className="px-3 py-1.5 rounded-control border border-border bg-ground hover:bg-raised text-xs text-ink pressable text-start"
                  >
                    {promptText}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <>
              {chatData?.summarized_through && (
                <div className="text-center text-xs text-faint py-1 border-b border-rule">
                  {t.chatUi.summarized}
                </div>
              )}

              {messages.map((m) => {
                const isUser = m.role === "user";
                return (
                  <div
                    key={m.id}
                    className={`flex flex-col ${isUser ? "items-end" : "items-start"} gap-1.5`}
                  >
                    <div
                      className={`max-w-[85%] sm:max-w-[75%] rounded-panel px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
                        isUser
                          ? "bg-primary text-on-primary"
                          : "bg-raised border border-rule text-ink"
                      }`}
                    >
                      {m.source && (m.source === "telegram" || m.source === "web") && (
                        <div className={`text-xs mb-1 ${isUser ? "opacity-75" : "text-faint"}`}>
                          {t.chatUi.from[m.source] || m.source}
                        </div>
                      )}
                      <div>{m.text}</div>

                      {!isUser &&
                        ((m.run_id && (m.changes || 0) > 0) || (isSuperAdmin && m.trace)) && (
                          <div className="mt-2 pt-2 border-t border-border/50 flex items-center justify-between gap-2 text-xs">
                            <div className="flex items-center gap-2">
                              {m.run_id &&
                                (m.changes || 0) > 0 &&
                                (m.undone ? (
                                  <span className="text-faint">{t.undone}</span>
                                ) : (
                                  <Button
                                    size="xs"
                                    variant="secondary"
                                    onClick={() => m.run_id && handleUndo(m.run_id)}
                                  >
                                    {t.undo}
                                  </Button>
                                ))}
                            </div>
                            {isSuperAdmin && m.trace && (
                              <button
                                type="button"
                                onClick={() => m.trace && openTrace(m.trace)}
                                className="text-brand hover:underline font-medium"
                              >
                                {t.tracesUi.open}{" "}
                                <span className="inline-block rtl:rotate-180" aria-hidden="true">
                                  ↗
                                </span>
                              </button>
                            )}
                          </div>
                        )}
                    </div>

                    {Array.isArray(m.proposals) &&
                      m.proposals.map((prop) => (
                        <div
                          key={prop.id}
                          className="max-w-[85%] sm:max-w-[75%] w-full rounded-panel border border-border bg-surface p-3.5 space-y-2.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <Badge tone="brand">{t.chatUi.types[prop.type] || prop.type}</Badge>
                            {prop.status && prop.status !== "open" && (
                              <Badge tone={prop.status === "approved" ? "positive" : "neutral"}>
                                {t.chatUi[prop.status] || prop.status}
                              </Badge>
                            )}
                          </div>
                          {prop.reason && <p className="text-xs text-muted">{tr(prop.reason)}</p>}
                          <ProposalDetails proposal={prop} />
                          {prop.status === "open" && (
                            <div className="flex items-center justify-end gap-2 pt-1">
                              <Button
                                size="xs"
                                variant="ghost"
                                onClick={() => handleProposal(prop.id, "reject")}
                              >
                                {t.chatUi.no}
                              </Button>
                              <Button
                                size="xs"
                                variant="primary"
                                onClick={() => handleProposal(prop.id, "approve")}
                              >
                                {t.chatUi.apply}
                              </Button>
                            </div>
                          )}
                        </div>
                      ))}
                  </div>
                );
              })}

              {sending && (
                <div className="text-xs text-faint px-1">
                  {slowNotice ? t.chatUi.later : t.chatUi.thinking}
                </div>
              )}
              <div ref={listEndRef} />
            </>
          )}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
          className="border-t border-border p-3 flex items-center gap-2 bg-ground/40 rounded-b-panel"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t.chatUi.placeholder}
            enterKeyHint="send"
            disabled={sending}
            className="flex-1 h-10 px-3 rounded-control border border-control bg-surface text-sm text-ink placeholder:text-faint focus:outline-none focus:border-brand"
          />
          <Button type="submit" variant="primary" disabled={sending || !input.trim()}>
            <IconSend className="w-4 h-4 rtl:rotate-180" />
            <span>{t.chatUi.send}</span>
          </Button>
        </form>
      </Panel>
    </div>
  );
}
