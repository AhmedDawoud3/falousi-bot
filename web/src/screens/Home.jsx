import { useRef, useState } from "react";
import EntryForm from "../EntryForm";
import { useLang } from "../i18n";
import { api, fmt, monthName, newId, useData } from "../lib";
import { Button, Loading, Message, Money, Panel, Section } from "../ui";
import { encodeWav } from "../wav";
import { EntryRow } from "./Entries";

function Rosette() {
  return (
    <svg className="absolute -end-16 -top-16 w-64 h-64 opacity-25 pointer-events-none" viewBox="-100 -100 200 200" aria-hidden="true">
      <g fill="none" stroke="var(--note-line)" strokeWidth=".7">
        {[0, 15, 30, 45, 60, 75, 90, 105, 120, 135, 150, 165].map((angle) => (
          <ellipse key={angle} rx="96" ry="30" transform={`rotate(${angle})`} />
        ))}
        <circle r="96" />
        <circle r="30" />
      </g>
    </svg>
  );
}

function FreeNumber({ data }) {
  const { t, lang } = useLang();
  const { budget_pt: budget, used_pt: used, remaining_pt: remaining, guidance } = data;
  const share = budget ? Math.min(100, (used / budget) * 100) : 0;
  return (
    <div className="note-card relative overflow-hidden rounded-xl p-5 grid gap-3">
      <Rosette />
      <div className="note-muted text-sm relative">{monthName(data.month, lang)}</div>
      <div className="relative">
        <div className="note-muted text-sm">{t("left")}</div>
        <div className="text-5xl sm:text-6xl font-bold leading-none tracking-tight">
          <bdi dir="ltr">{fmt(remaining)}</bdi> <span className="text-2xl font-medium opacity-80">{t("egp")}</span>
        </div>
        <div className="note-muted text-sm mt-1">
          {t("of")} <span dir="ltr">{fmt(budget)}</span> {t("egp")}
        </div>
      </div>
      <div className="relative note-track h-2 rounded-full overflow-hidden" role="img" aria-label={`${fmt(used)} / ${fmt(budget)}`}>
        <div className="note-fill meter-fill h-full rounded-full" style={{ width: `${share}%` }} />
      </div>
      <div className="relative text-sm grid gap-1">
        {remaining < 0 ? (
          <div className="font-semibold">{t("overBudget")}</div>
        ) : (
          <div>
            {t("safePerDay")}: <b dir="ltr">{fmt(guidance.safe_per_day_pt)}</b> {t("egp")}. <span className="note-muted">{guidance.days_left} {t("daysLeft")}</span>
          </div>
        )}
        {guidance.projected_pt != null && guidance.projected_pt > budget && (
          <div className="note-muted">
            {t("projected")} <span dir="ltr">{fmt(guidance.projected_pt)}</span> {t("egp")}
            {guidance.run_out_date && (
              <>
                {" "}
                {t("runOut")} <span dir="ltr">{guidance.run_out_date}</span>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function Chat({ onChanged, pending, canRead }) {
  const { t } = useLang();
  const [text, setText] = useState("");
  const [reply, setReply] = useState("");
  const [status, setStatus] = useState("");
  const [recording, setRecording] = useState(false);
  const recorder = useRef(null);

  async function send(words) {
    setStatus(t("thinking"));
    setReply("");
    try {
      const answer = await api("message", { method: "POST", body: { id: newId(), text: words } });
      setReply(answer.reply);
      setStatus("");
      onChanged();
    } catch {
      setStatus(t("failed"));
    }
  }

  async function startRecording() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setStatus(t("micBlocked"));
      return;
    }
    const context = new AudioContext();
    const source = context.createMediaStreamSource(stream);
    const processor = context.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    const started = Date.now();
    processor.onaudioprocess = (event) => chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
    source.connect(processor);
    processor.connect(context.destination);
    recorder.current = async () => {
      processor.disconnect();
      source.disconnect();
      stream.getTracks().forEach((track) => track.stop());
      const audio = new Blob([encodeWav(chunks, context.sampleRate)], { type: "audio/wav" });
      await context.close();
      setRecording(false);
      setStatus(t("thinking"));
      setReply("");
      try {
        const answer = await api("voice", {
          method: "POST",
          body: audio,
          headers: { "Content-Type": "audio/wav", "X-Message-Id": newId(), "X-Seconds": String(Math.ceil((Date.now() - started) / 1000)) },
        });
        setReply(answer.reply);
        setStatus("");
        onChanged();
      } catch {
        setStatus(t("failed"));
      }
    };
    setRecording(true);
    setStatus(t("listening"));
  }

  async function sendImage(event) {
    const image = event.target.files[0];
    event.target.value = "";
    if (!image) return;
    setStatus(t("thinking"));
    setReply("");
    try {
      const answer = await api("screenshot", { method: "POST", body: image, headers: { "Content-Type": image.type, "X-Message-Id": newId() } });
      setReply(answer.reply);
      setStatus("");
      onChanged();
    } catch {
      setStatus(t("failed"));
    }
  }

  function submit(event) {
    event.preventDefault();
    if (text.trim()) {
      send(text.trim());
      setText("");
    }
  }

  return (
    <div className="grid gap-3">
      {pending && (
        <div className="bg-wait-soft border border-wait rounded-lg p-3 grid gap-2">
          <div className="text-sm font-semibold text-wait">{t("waiting")}</div>
          <p className="text-sm whitespace-pre-line">{pending}</p>
          <div className="flex gap-2">
            <Button kind="main" onClick={() => send("أيوه")}>
              {t("yes")}
            </Button>
            <Button onClick={() => send("لأ")}>{t("no")}</Button>
          </div>
        </div>
      )}
      <form onSubmit={submit} className="flex gap-2 items-stretch">
        <input id="chat-text" aria-label={t("placeholder")} placeholder={t("placeholder")} value={text} onChange={(event) => setText(event.target.value)} dir="auto" />
        <Button kind="main" type="submit" disabled={!text.trim()}>
          {t("send")}
        </Button>
        <Button kind={recording ? "danger" : "plain"} onClick={recording ? () => recorder.current() : startRecording} aria-label={recording ? t("stop") : t("record")}>
          {recording ? t("stop") : (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          )}
        </Button>
      </form>
      {canRead && (
        <label className="text-sm text-muted underline cursor-pointer justify-self-start">
          {t("upload")}
          <input id="chat-image" type="file" accept="image/*" className="hidden" onChange={sendImage} />
        </label>
      )}
      <Message text={status} />
      {reply && (
        <div className="bg-brand-soft rounded-lg p-3 text-sm whitespace-pre-line" dir="rtl" lang="ar">
          {reply}
        </div>
      )}
    </div>
  );
}

export default function Home() {
  const { t } = useLang();
  const state = useData("home");
  const planner = useData("planner");
  const [adding, setAdding] = useState(false);
  const { data, reload } = state;
  if (!data) return <Loading state={state} />;
  const goals = (planner.data?.goals || []).filter((goal) => goal.status === "active");
  return (
    <div className="grid gap-6">
      <FreeNumber data={data} />
      {data.insight && (
        <p className="text-sm border-s-2 border-brand ps-3 whitespace-pre-line" dir="auto">
          {data.insight}
        </p>
      )}
      <Chat onChanged={reload} pending={data.pending} canRead={data.reads_screenshots} />
      {adding ? (
        <Panel>
          <EntryForm
            accounts={data.accounts}
            categories={data.categories}
            goals={goals}
            onCancel={() => setAdding(false)}
            onSaved={() => {
              setAdding(false);
              reload();
            }}
          />
        </Panel>
      ) : (
        <Button onClick={() => setAdding(true)}>{t("addEntry")}</Button>
      )}
      {goals.length > 0 && (
        <Section title={t("goals")}>
          <div className="grid gap-2">
            {goals.slice(0, 3).map((goal) => (
              <div key={goal.id} className="flex justify-between gap-3 text-sm">
                <span>{goal.name}</span>
                <span className="text-muted">{goal.ready ? t("ready") : goal.ready_month ? `${t("readyIn")} ${goal.ready_month}` : <Money pt={goal.left_pt} />}</span>
              </div>
            ))}
          </div>
        </Section>
      )}
      <Section title={t("recent")}>
        {data.recent.length === 0 ? (
          <Message text={t("noEntries")} />
        ) : (
          <div className="divide-y divide-line">
            {data.recent.map((entry) => (
              <EntryRow key={entry.id} entry={entry} />
            ))}
          </div>
        )}
      </Section>
      <Section title={t("accounts")}>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {data.accounts
            .filter((account) => !account.archived)
            .map((account) => (
              <Panel key={account.id} className="grid gap-1">
                <span className="text-sm text-muted">{account.name}</span>
                <Money pt={account.balance_pt} className="font-semibold" />
              </Panel>
            ))}
        </div>
      </Section>
    </div>
  );
}
