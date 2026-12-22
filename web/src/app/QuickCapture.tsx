import { lazy, Suspense, useRef, useState } from "react";
import { toast } from "sonner";
import { api, emitEntryRemoved, sendAudio, sendImage } from "@/api/api";
import { BorderBeam } from "@/components/aceternity";
import { useLanguage } from "@/i18n";
import type { Entry, Friend } from "@/types/domain";
import { IconClose } from "@/ui/Icons";
import { shortId } from "@/ui/money";
import { Button } from "@/ui/ui";
import { QuickCaptureForm } from "./QuickCaptureForm";
import { announceSavedEntry, type SavedResponse } from "./saveFeedback";
import type { WavRecorderHandle } from "./wav";

const QuestionControls = lazy(() =>
  import("./QuestionControls").then((m) => ({ default: m.QuestionControls })),
);
const QuickCaptureReply = lazy(() =>
  import("./QuickCaptureReply").then((m) => ({ default: m.QuickCaptureReply })),
);

const DRAFT_STORAGE_KEY = "falousi.captureDraft";

function loadTextDraft(): { id: string; text: string } {
  try {
    const parsed = JSON.parse(localStorage.getItem(DRAFT_STORAGE_KEY) || "null") as {
      id?: string;
      text?: string;
    } | null;
    if (parsed?.text?.trim()) return { id: parsed.id || shortId(), text: parsed.text };
  } catch {}
  return { id: shortId(), text: "" };
}

function saveTextDraft(text: string, id: string): void {
  try {
    if (String(text || "").trim())
      localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify({ id, text }));
    else localStorage.removeItem(DRAFT_STORAGE_KEY);
  } catch {}
}

function clearTextDraft(): void {
  try {
    localStorage.removeItem(DRAFT_STORAGE_KEY);
  } catch {}
}

type WebkitWindow = Window & typeof globalThis & { webkitAudioContext?: typeof AudioContext };

export interface QuestionInfo {
  type?: string;
  has_pending?: boolean;
  choices?: string[];
  seed?: string;
}

export interface ReplyBoxState {
  text: string;
  heard: string;
  undo: { run_id?: string } | null;
  entry: Entry | null;
  understood: Record<string, unknown> | null;
  question: QuestionInfo | null;
  choices: string[];
  undone?: boolean;
}

export interface QuickCaptureProps {
  pending?: string;
  pendingChoices?: string[];
  pendingType?: string;
  friends?: Friend[];
  readsScreenshots?: boolean;
  onOpenForm?: () => void;
  onEditEntry?: (entry: Entry, field?: string) => void;
  onAfterAction?: (res?: unknown) => void;
}

export function QuickCapture({
  pending = "",
  pendingChoices = [],
  pendingType = "",
  friends = [],
  readsScreenshots = false,
  onOpenForm,
  onEditEntry,
  onAfterAction,
}: QuickCaptureProps) {
  const { lang, t, tr } = useLanguage();
  const [draft, setDraft] = useState(loadTextDraft);
  const text = draft.text;
  const [focused, setFocused] = useState(false);
  const [busyMode, setBusyMode] = useState("");
  const busy = Boolean(busyMode);
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const [failedVoice, setFailedVoice] = useState<{
    blob: Blob;
    seconds: number;
    id: string;
  } | null>(null);
  const [replyBox, setReplyBox] = useState<ReplyBoxState | null>(null);
  const [missingAmount, setMissingAmount] = useState("");

  const recorderRef = useRef<WavRecorderHandle | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const actionDraftRef = useRef<{ text: string; id: string }>({ text: "", id: "" });
  const canMic = Boolean(
    typeof navigator !== "undefined" &&
      typeof navigator.mediaDevices?.getUserMedia === "function" &&
      typeof window !== "undefined" &&
      (typeof window.AudioContext === "function" ||
        typeof (window as WebkitWindow).webkitAudioContext === "function"),
  );

  function updateText(nextText: string) {
    setDraft((prev) => {
      if (prev.text === nextText) return prev;
      const next = { id: shortId(), text: nextText };
      saveTextDraft(next.text, next.id);
      return next;
    });
  }

  function applyResponse(
    res:
      | (SavedResponse & {
          reply?: string;
          heard?: string;
          question?: QuestionInfo;
          choices?: string[];
        })
      | null,
  ) {
    if (res?.entry) {
      announceSavedEntry(res, t, tr, { showToast: false });
    }
    if (res?.reply || res?.entry || res?.question) {
      setReplyBox({
        text: res.reply || "",
        heard: res.heard || "",
        undo: res.undo || null,
        entry: res.entry || null,
        understood: res.understood || null,
        question: res.question || null,
        choices: res.choices || res.question?.choices || [],
      });
      setMissingAmount("");
    }
    onAfterAction?.(res);
  }

  async function submitText(rawText: string, { fromInput = false } = {}) {
    const clean = String(rawText || "").trim();
    if (!clean || busy) return;
    let draftId: string;
    if (fromInput) {
      draftId = draft.id;
    } else {
      if (actionDraftRef.current.text !== clean) {
        actionDraftRef.current = { text: clean, id: shortId() };
      }
      draftId = actionDraftRef.current.id;
    }
    setBusyMode("understanding");
    try {
      const res = await api("message", {
        method: "POST",
        body: { id: draftId, text: clean, lang },
      });
      if (fromInput) {
        clearTextDraft();
        setDraft({ id: shortId(), text: "" });
      } else {
        actionDraftRef.current = { text: "", id: "" };
      }
      applyResponse(res);
    } catch {
      toast.error(t.chatUi.failed);
    } finally {
      setBusyMode("");
    }
  }

  async function submitMissingAmount(questionInfo?: QuestionInfo | null) {
    const clean = String(missingAmount || "").trim();
    if (!clean || busy) return;
    const payload =
      questionInfo && questionInfo.has_pending === false && questionInfo.seed
        ? `${questionInfo.seed} ${clean}`
        : clean;
    await submitText(payload);
  }

  async function retryVoice() {
    if (!failedVoice || busy) return;
    setBusyMode("reading");
    try {
      const res = await sendAudio(failedVoice.blob, failedVoice.seconds, failedVoice.id);
      setFailedVoice(null);
      applyResponse(res);
    } catch {
      toast.error(`${t.voiceNotSent} ${t.retry}`);
    } finally {
      setBusyMode("");
    }
  }

  async function toggleRecord() {
    if (busy) return;
    if (recording && recorderRef.current) {
      setBusyMode("reading");
      try {
        const { blob, seconds } = await recorderRef.current.stop();
        recorderRef.current = null;
        setRecording(false);
        setRecSeconds(0);
        const voiceId = shortId();
        try {
          const res = await sendAudio(blob, seconds, voiceId);
          setFailedVoice(null);
          applyResponse(res);
        } catch {
          setFailedVoice({ blob, seconds, id: voiceId });
          toast.error(`${t.voiceNotSent} ${t.retry}`);
        }
      } catch {
        toast.error(t.chatUi.failed);
      } finally {
        setBusyMode("");
      }
      return;
    }

    setFailedVoice(null);
    try {
      setRecSeconds(0);
      const { startWavRecording } = await import("./wav");
      const rec = await startWavRecording({ onTick: (s) => setRecSeconds(s) });
      recorderRef.current = rec;
      setRecording(true);
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  async function cancelRecord() {
    if (recorderRef.current) {
      await recorderRef.current.cancel();
      recorderRef.current = null;
    }
    setRecording(false);
    setRecSeconds(0);
  }

  async function handleImageFile(file?: File | null) {
    if (!file || busy) return;
    setBusyMode("reading");
    try {
      const res = await sendImage(file);
      applyResponse(res);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      toast.error(msg === "image" ? t.chatUi.imageInvalid : t.chatUi.imageFailed);
    } finally {
      setBusyMode("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleUndo(runId?: string, entryId?: string) {
    if (!runId) return;
    try {
      await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
      if (entryId) emitEntryRemoved(entryId);
      setReplyBox((prev) => (prev ? { ...prev, undo: null, undone: true } : null));
      onAfterAction?.();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  const understood =
    replyBox?.understood ||
    (replyBox?.entry
      ? {
          amount_pt: replyBox.entry.amount_pt,
          merchant: replyBox.entry.merchant || "",
          items: (replyBox.entry.receipt?.lines || []).map((l) => l.name).filter(Boolean),
          time: replyBox.entry.time || "",
          account: replyBox.entry.account || "",
          account_name: replyBox.entry.account || "",
          note: replyBox.entry.note || "",
        }
      : null);

  const suppressDuplicateReply = Boolean(
    replyBox && !replyBox.entry && pending && replyBox.question?.has_pending,
  );

  return (
    <div className="space-y-2.5">
      {pending && (
        <div
          className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 rounded-panel border bg-warning-soft text-warning-ink"
          style={{ borderColor: "var(--warning-border)" }}
        >
          <div className="min-w-0">
            <div className="text-xs font-semibold">{t.pendingTitle}</div>
            <p className="text-sm mt-0.5 text-ink">{tr(pending)}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Suspense fallback={null}>
              <QuestionControls
                questionType={pendingType}
                choices={pendingChoices}
                questionInfo={{ has_pending: true }}
                busy={busy}
                missingAmount={missingAmount}
                setMissingAmount={setMissingAmount}
                onSubmitText={submitText}
                onSubmitMissingAmount={submitMissingAmount}
                onOpenForm={onOpenForm}
              />
            </Suspense>
          </div>
        </div>
      )}

      <div
        onFocusCapture={() => setFocused(true)}
        onBlurCapture={() => setFocused(false)}
        className="relative overflow-hidden bg-surface border border-border rounded-panel p-2.5 sm:px-3.5 sm:py-2.5 shadow-card transition-colors focus-within:border-brand/60"
      >
        <BorderBeam active={focused || recording} size={140} duration={7} />
        <QuickCaptureForm
          recording={recording}
          recSeconds={recSeconds}
          text={text}
          friends={friends}
          onUpdateText={updateText}
          busy={busy}
          busyMode={busyMode}
          readsScreenshots={readsScreenshots}
          canMic={canMic}
          fileRef={fileRef}
          onImageFile={handleImageFile}
          onSubmitText={submitText}
          onToggleRecord={toggleRecord}
          onCancelRecord={cancelRecord}
          onOpenForm={onOpenForm}
        />
        {busy && (
          <div
            className="flex items-center gap-2 mt-1.5 px-1 text-xs font-medium text-brand"
            role="status"
          >
            <span className="w-1.5 h-1.5 rounded-full bg-brand animate-pulse" />
            <span>{busyMode === "reading" ? t.statusReading : t.statusUnderstanding}</span>
          </div>
        )}
        {failedVoice && !busy && !recording && (
          <div
            className="flex items-center justify-between gap-2 mt-2 px-3 py-2 rounded-control border border-negative/30 bg-negative-soft text-negative-ink text-xs"
            role="alert"
          >
            <span>{t.voiceNotSent}</span>
            <div className="flex items-center gap-1.5 shrink-0">
              <Button type="button" size="xs" variant="secondary" onClick={retryVoice}>
                {t.retry}
              </Button>
              <button
                type="button"
                onClick={() => setFailedVoice(null)}
                aria-label={t.close}
                className="p-1 text-faint hover:text-ink pressable cursor-pointer"
              >
                <IconClose />
              </button>
            </div>
          </div>
        )}
        <div className="hidden sm:flex items-center justify-between mt-1.5 px-1 text-xs text-faint">
          <span>{t.quickHint}</span>
        </div>
      </div>

      {replyBox && !suppressDuplicateReply && (
        <Suspense fallback={null}>
          <QuickCaptureReply
            replyBox={replyBox}
            understood={understood}
            busy={busy}
            missingAmount={missingAmount}
            setMissingAmount={setMissingAmount}
            onSubmitText={submitText}
            onSubmitMissingAmount={submitMissingAmount}
            onOpenForm={onOpenForm}
            onEditEntry={onEditEntry}
            onUndo={handleUndo}
            onDismiss={() => setReplyBox(null)}
          />
        </Suspense>
      )}
    </div>
  );
}
