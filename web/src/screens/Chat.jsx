import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import clsx from "clsx";
import { useLanguage } from "../i18n.jsx";
import { api } from "../lib.js";
import { Badge, Button, Icon, Money, Skeleton } from "../ui.jsx";

const PLAN_FIELDS = ["free", "income", "fixed", "invest", "safety"];
const SPLIT_FIELDS = ["free", "fixed", "invest", "safety"];

/** What a proposal will change, in words and app-formatted amounts. Shared with the Inbox. */
export function ProposalDetails({ type, payload = {} }) {
  const { t, tr } = useLanguage();
  const c = t.chatUi;
  const row = (label, value) => (
    <div key={label} className="flex items-baseline justify-between gap-3">
      <span className="text-muted">{label}</span>
      <span className="font-medium text-ink text-end">{value}</span>
    </div>
  );
  let rows;
  if (type === "account") {
    rows = [
      row(payload.name, c.accountTypes[payload.type] || payload.type),
      row(c.fields.balance, <Money pt={payload.opening_balance_pt} />),
    ];
  } else if (type === "goal") {
    rows = [row(payload.name, <Money pt={payload.price_pt} />)];
    if (payload.priority) rows.push(row(c.fields.priority, <span className="num">{payload.priority}</span>));
  } else if (type === "budget" || type === "split") {
    rows = PLAN_FIELDS.filter((name) => payload[name] != null).map((name) => row(c.fields[name], <Money pt={payload[name]} />));
  } else if (type === "allocation") {
    rows = [
      row(c.fields.income, <Money pt={payload.income} />),
      ...SPLIT_FIELDS.filter((name) => payload[name]).map((name) => row(c.fields[name], <Money pt={payload[name]} />)),
      ...(payload.goals || []).filter((goal) => goal.pt).map((goal) => row(tr(goal.name), <Money pt={goal.pt} />)),
    ];
    if (payload.unassigned) rows.push(row(t.incomeUi.unassigned, <Money pt={payload.unassigned} />));
  } else if (type === "mode") {
    rows = [row(t.incomeUi.modeTitle, t.incomeUi[payload.mode] || payload.mode)];
  } else if (type === "profile") {
    return (
      <p dir="auto" className="p-2 rounded bg-surface border border-line text-xs text-ink whitespace-pre-wrap break-words">
        {payload.profile}
      </p>
    );
  } else {
    return (
      <div className="p-2 rounded bg-surface border border-line num text-xs text-muted overflow-x-auto" dir="ltr">
        {JSON.stringify(payload)}
      </div>
    );
  }
  return <div className="p-2.5 rounded bg-surface border border-line text-[13px] space-y-1.5">{rows}</div>;
}

function ProposalCard({ proposal, onDecide, deciding }) {
  const { t } = useLanguage();
  const c = t.chatUi;
  return (
    <div className="p-3 rounded-md bg-raised border border-rule space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <Badge tone="brand">{c.types[proposal.type] || proposal.type}</Badge>
        {proposal.status === "approved" && <Badge tone="ok">{c.approved}</Badge>}
        {proposal.status === "rejected" && <Badge tone="neutral">{c.rejected}</Badge>}
      </div>
      <ProposalDetails type={proposal.type} payload={proposal.payload} />
      {proposal.reason && (
        <p dir="auto" className="text-xs text-muted leading-relaxed whitespace-pre-wrap">
          {proposal.reason}
        </p>
      )}
      {proposal.status === "open" && (
        <div className="flex items-center gap-2">
          <Button size="sm" variant="brand" disabled={deciding} onClick={() => onDecide(proposal.id, "approve")}>
            <Icon name="check" className="w-3.5 h-3.5" />
            {c.apply}
          </Button>
          <Button size="sm" variant="secondary" disabled={deciding} onClick={() => onDecide(proposal.id, "reject")}>
            {c.no}
          </Button>
        </div>
      )}
    </div>
  );
}

function Bubble({ role, children }) {
  const mine = role === "user";
  return (
    <div className={clsx("flex", mine ? "justify-end" : "justify-start")}>
      <div
        dir="auto"
        className={clsx(
          "max-w-[85%] md:max-w-[70%] px-3.5 py-2.5 rounded-lg text-sm leading-relaxed whitespace-pre-wrap break-words",
          mine ? "bg-primary text-on-primary" : "bg-raised border border-rule text-ink"
        )}
      >
        {children}
      </div>
    </div>
  );
}

export function Chat() {
  const { t, lang } = useLanguage();
  const c = t.chatUi;
  const [messages, setMessages] = useState(null);
  const [summarized, setSummarized] = useState("");
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");
  const [deciding, setDeciding] = useState(false);
  const [threads, setThreads] = useState([]);
  const [thread, setThread] = useState("quick"); // Telegram and the capture bar write to the Quick thread

  const loadThreads = useCallback(() => {
    return api("threads")
      .then((res) => setThreads(res.threads || []))
      .catch(() => {});
  }, []);

  const load = useCallback(() => {
    return api(`chat?thread=${encodeURIComponent(thread)}`)
      .then((res) => {
        setMessages(res.messages || []);
        setSummarized(res.summarized_through || "");
        return res;
      })
      .catch(() => {
        setMessages((old) => old || []);
        return null;
      });
  }, [thread]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    loadThreads();
  }, [loadThreads]);

  function openThread(id) {
    if (id === thread) return;
    setMessages(null);
    setThread(id);
  }

  async function newThread() {
    try {
      const res = await api("threads", { method: "POST" });
      setMessages([]);
      setThread(res.id);
      loadThreads();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function renameThread() {
    const current = threads.find((item) => item.id === thread);
    const title = window.prompt(c.renameThread, current?.title || "");
    if (!title?.trim()) return;
    try {
      await api(`threads/${thread}`, { method: "PATCH", body: { title: title.trim() } });
      loadThreads();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function deleteThread() {
    if (!window.confirm(c.confirmDeleteThread)) return;
    try {
      await api(`threads/${thread}`, { method: "DELETE" });
      setThread("quick");
      loadThreads();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  useEffect(() => {
    // The page scrolls, not a box, so the composer stays above the phone's capture dock.
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
  }, [messages, sending]);

  async function send(value) {
    const body = value.trim();
    if (!body || sending) return;
    setSending(body);
    setText("");
    try {
      const res = await api("chat", { method: "POST", body: { text: body, thread } });
      if (res.messages) setMessages(res.messages);
      setSummarized(res.summarized_through || "");
      loadThreads();
    } catch {
      // A slow reply can outlive the request: when the message was saved, the answer shows up on a reload.
      const res = await load();
      if (res?.messages?.some((message) => message.role === "user" && message.text === body)) {
        toast(c.later);
        setTimeout(load, 30000);
        setTimeout(load, 90000);
      } else {
        toast.error(c.failed);
        setText(body);
      }
    } finally {
      setSending("");
    }
  }

  async function decide(id, action) {
    setDeciding(true);
    try {
      await api(`proposals/${id}/${action}`, { method: "POST" });
      toast.success(action === "approve" ? c.approved : c.rejected);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setDeciding(false);
    }
  }

  async function undoRun(id) {
    try {
      await api(`runs/${id}/undo`, { method: "POST" });
      toast.success(t.undone);
      load();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function startOver() {
    if (!window.confirm(c.confirmStartOver)) return;
    try {
      await api(`chat?thread=${encodeURIComponent(thread)}`, { method: "DELETE" });
      setMessages([]);
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  if (!messages) return <Skeleton rows={4} />;

  const empty = messages.length === 0 && !sending;

  return (
    <div className="max-w-3xl mx-auto flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <nav aria-label={c.threads} className="flex-1 min-w-0 flex gap-1.5 overflow-x-auto pb-1">
          {threads.map((item) => (
            <button
              key={item.id}
              type="button"
              disabled={Boolean(sending)}
              onClick={() => openThread(item.id)}
              aria-current={item.id === thread ? "page" : undefined}
              className={clsx(
                "pressable shrink-0 max-w-[12rem] truncate px-3 py-1.5 rounded-md border text-[13px]",
                item.id === thread ? "bg-surface border-control text-ink font-medium" : "border-rule text-muted hover-surface",
              )}
            >
              {item.id === "quick" ? c.quickThread : item.title || c.newThread}
            </button>
          ))}
        </nav>
        <Button variant="secondary" size="xs" disabled={Boolean(sending)} onClick={newThread} title={c.newThread}>
          <Icon name="plus" className="w-3.5 h-3.5" />
        </Button>
      </div>
      <div className="flex justify-end gap-1">
        {thread !== "quick" && (
          <>
            <Button variant="ghost" size="xs" disabled={Boolean(sending)} onClick={renameThread}>
              {c.rename}
            </Button>
            <Button variant="ghost" size="xs" disabled={Boolean(sending)} onClick={deleteThread}>
              {c.deleteThread}
            </Button>
          </>
        )}
        {messages.length > 0 && (
          <Button variant="ghost" size="xs" disabled={Boolean(sending)} onClick={startOver}>
            {c.startOver}
          </Button>
        )}
      </div>

      {empty && (
        <div className="p-4 rounded-lg bg-raised border border-rule space-y-3">
          <div className="flex items-center gap-2">
            <span className="w-8 h-8 rounded-md bg-surface border border-line inline-flex items-center justify-center text-brand shrink-0">
              <Icon name="chat" className="w-4 h-4" />
            </span>
            <h2 className="text-base font-semibold text-ink">{c.introTitle}</h2>
          </div>
          <p className="text-[13px] text-muted leading-relaxed">{c.intro}</p>
          <div className="flex flex-wrap gap-2">
            {c.starters.map((starter) => (
              <button
                key={starter}
                type="button"
                onClick={() => send(starter)}
                className="pressable px-3 py-2 rounded-md bg-surface border border-control text-[13px] text-ink hover-surface text-start"
              >
                {starter}
              </button>
            ))}
          </div>
        </div>
      )}

      {messages.map((message) => (
        <div key={message.id} className="space-y-2">
          <Bubble role={message.role}>{message.text}</Bubble>
          {c.from[message.source] && (
            <p className={clsx("text-[11px] text-faint px-1", message.role === "user" ? "text-end" : "text-start")}>{c.from[message.source]}</p>
          )}
          {message.run_id && (
            <div className="flex items-center gap-2 px-1">
              {message.undone ? (
                <Badge tone="wait">{t.undone}</Badge>
              ) : (
                <Button variant="secondary" size="xs" onClick={() => undoRun(message.run_id)}>
                  {t.undo}
                </Button>
              )}
            </div>
          )}
          {message.proposals?.length > 0 && (
            <div className="max-w-[85%] md:max-w-[70%] space-y-2">
              {message.proposals.map((proposal) => (
                <ProposalCard key={proposal.id} proposal={proposal} onDecide={decide} deciding={deciding} />
              ))}
            </div>
          )}
          {message.id === summarized && (
            <div className="flex items-center gap-3 py-1 text-[11px] text-faint" role="note">
              <span className="flex-1 border-t border-rule" />
              {c.summarized}
              <span className="flex-1 border-t border-rule" />
            </div>
          )}
        </div>
      ))}

      {sending && (
        <>
          <Bubble role="user">{sending}</Bubble>
          <div className="flex justify-start" aria-live="polite">
            <div className="px-3.5 py-2.5 rounded-lg bg-raised border border-rule text-sm text-muted inline-flex items-center gap-2">
              <span className="inline-flex gap-1" aria-hidden="true">
                <span className="w-1.5 h-1.5 rounded-full bg-brand animate-pulse" />
                <span className="w-1.5 h-1.5 rounded-full bg-brand animate-pulse [animation-delay:150ms]" />
                <span className="w-1.5 h-1.5 rounded-full bg-brand animate-pulse [animation-delay:300ms]" />
              </span>
              {c.thinking}
            </div>
          </div>
        </>
      )}

      <form
        className="flex items-end gap-2 pt-1"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <textarea
          value={text}
          rows={2}
          maxLength={2000}
          dir="auto"
          lang={lang}
          placeholder={c.placeholder}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              send(text);
            }
          }}
          className="flex-1 min-w-0 max-h-48 resize-y rounded-md bg-raised border border-control px-3 py-2 text-base md:text-[13px] text-ink placeholder:text-faint focus:border-ink focus:bg-surface"
        />
        <Button type="submit" size="lg" disabled={!text.trim() || Boolean(sending)} aria-label={c.send}>
          <Icon name="send" className="w-4 h-4 rtl:-scale-x-100" />
          <span className="hidden sm:inline">{c.send}</span>
        </Button>
      </form>
    </div>
  );
}
