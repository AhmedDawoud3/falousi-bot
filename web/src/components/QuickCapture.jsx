import { useRef, useState } from "react";
import { toast } from "sonner";
import { api, emitEntryRemoved, sendAudio, sendImage } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { egp, shortId } from "../lib/money.js";
import { announceSavedEntry } from "../lib/saveFeedback.js";
import { startWavRecording, supportsMicRecording } from "../lib/wav.js";
import { IconCamera, IconClose, IconMic, IconPlus, IconSend } from "./Icons.jsx";
import { Button } from "./ui.jsx";

const DRAFT_STORAGE_KEY = "falousi.captureDraft";

function loadTextDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return { id: shortId(), text: "" };
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.text === "string" && parsed.text.trim()) {
      return { id: parsed.id || shortId(), text: parsed.text };
    }
    return { id: shortId(), text: "" };
  } catch {
    return { id: shortId(), text: "" };
  }
}

function saveTextDraft(text, id) {
  try {
    if (String(text || "").trim()) {
      localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify({ id, text }));
    } else {
      localStorage.removeItem(DRAFT_STORAGE_KEY);
    }
  } catch {
    // Ignore storage unavailability or quota limits.
  }
}

function clearTextDraft() {
  try {
    localStorage.removeItem(DRAFT_STORAGE_KEY);
  } catch {
    // Ignore storage cleanup errors.
  }
}

export function QuickCapture({
  pending = "",
  pendingChoices = [],
  pendingType = "",
  readsScreenshots = false,
  onOpenForm,
  onEditEntry,
  onAfterAction,
}) {
  const { lang, t, tr } = useLanguage();
  const [draft, setDraft] = useState(loadTextDraft);
  const text = draft.text;
  const [busyMode, setBusyMode] = useState("");
  const busy = Boolean(busyMode);
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const [failedVoice, setFailedVoice] = useState(null);
  const [replyBox, setReplyBox] = useState(null);
  const [missingAmount, setMissingAmount] = useState("");

  const recorderRef = useRef(null);
  const fileRef = useRef(null);
  const actionDraftRef = useRef({ text: "", id: "" });
  const canMic = supportsMicRecording();

  function updateText(nextText) {
    setDraft((prev) => {
      if (prev.text === nextText) return prev;
      const next = { id: shortId(), text: nextText };
      saveTextDraft(next.text, next.id);
      return next;
    });
  }

  function applyResponse(res) {
    if (res?.entry) {
      announceSavedEntry(res, t, tr);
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

  async function submitText(rawText, { fromInput = false } = {}) {
    const clean = String(rawText || "").trim();
    if (!clean || busy) return;
    let draftId;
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

  async function submitMissingAmount(questionInfo) {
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
      const rec = await startWavRecording({
        onTick: (s) => setRecSeconds(s),
      });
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

  async function handleImageFile(file) {
    if (!file || busy) return;
    setBusyMode("reading");
    try {
      const res = await sendImage(file);
      applyResponse(res);
    } catch (err) {
      toast.error(err?.message === "image" ? t.chatUi.imageInvalid : t.chatUi.imageFailed);
    } finally {
      setBusyMode("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleUndo(runId, entryId) {
    if (!runId) return;
    try {
      await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
      if (entryId) emitEntryRemoved(entryId);
      toast.success(t.undone);
      setReplyBox((prev) => (prev ? { ...prev, undo: null, undone: true } : null));
      onAfterAction?.();
    } catch {
      toast.error(t.chatUi.failed);
    }
  }

  const understood = replyBox?.understood || (replyBox?.entry ? {
    amount_pt: replyBox.entry.amount_pt,
    merchant: replyBox.entry.merchant || "",
    items: (replyBox.entry.receipt?.lines || []).map((l) => l.name).filter(Boolean),
    time: replyBox.entry.time || "",
    account: replyBox.entry.account || "",
    account_name: replyBox.entry.account || "",
    note: replyBox.entry.note || "",
  } : null);

  const suppressDuplicateReply = Boolean(replyBox && !replyBox.entry && pending && replyBox.question?.has_pending);

  function renderQuestionControls(questionType, choices, questionInfo) {
    if (questionType === "merchant" || choices.length > 0) {
      return (
        <>
          {choices.map((choice) => (
            <Button
              key={choice}
              variant="secondary"
              size="sm"
              disabled={busy}
              onClick={() => submitText(choice)}
            >
              {choice}
            </Button>
          ))}
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={() => submitText(lang === "en" ? "no" : "لأ")}
          >
            {t.no}
          </Button>
        </>
      );
    }
    if (questionType === "amount") {
      return (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitMissingAmount(questionInfo);
          }}
          className="flex flex-wrap items-center gap-2"
        >
          <input
            type="number"
            step="0.01"
            min="0.01"
            inputMode="decimal"
            value={missingAmount}
            onChange={(e) => setMissingAmount(e.target.value)}
            placeholder={t.enterAmountPlaceholder}
            disabled={busy}
            className="w-28 h-8 px-2.5 rounded-control border border-control bg-surface text-sm text-ink num"
            dir="ltr"
          />
          <Button
            type="submit"
            variant="primary"
            size="sm"
            disabled={busy || !(Number(missingAmount) > 0)}
          >
            {t.saveAmount}
          </Button>
          {questionInfo?.has_pending !== false ? (
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => submitText(lang === "en" ? "no" : "لأ")}
            >
              {t.no}
            </Button>
          ) : (
            onOpenForm && (
              <Button variant="secondary" size="sm" onClick={onOpenForm}>
                {t.addEntry}
              </Button>
            )
          )}
        </form>
      );
    }
    return (
      <>
        <Button
          variant="primary"
          size="sm"
          disabled={busy}
          onClick={() => submitText(lang === "en" ? "yes" : "أيوه")}
        >
          {t.yes}
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={busy}
          onClick={() => submitText(lang === "en" ? "no" : "لأ")}
        >
          {t.no}
        </Button>
      </>
    );
  }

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
            {renderQuestionControls(pendingType, pendingChoices, { has_pending: true })}
          </div>
        </div>
      )}

      <div className="bg-surface border border-border rounded-panel p-2.5 sm:px-3.5 sm:py-2.5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitText(text, { fromInput: true });
          }}
          className="flex flex-wrap md:flex-nowrap items-center gap-2"
        >
          {recording ? (
            <div className="flex-1 min-w-0 flex items-center justify-between gap-3 h-10 px-3 rounded-control bg-negative-soft text-negative-ink">
              <span className="inline-flex items-center gap-2 text-sm font-medium">
                <span className="w-2 h-2 rounded-full bg-negative animate-pulse" />
                <span>{t.recording}</span>
              </span>
              <span className="num text-xs font-semibold">{recSeconds}s</span>
            </div>
          ) : (
            <input
              type="text"
              value={text}
              onChange={(e) => updateText(e.target.value)}
              onPaste={(e) => {
                if (!readsScreenshots) return;
                const file = Array.from(e.clipboardData?.files || []).find((f) => f.type.startsWith("image/"));
                if (file) {
                  e.preventDefault();
                  handleImageFile(file);
                }
              }}
              placeholder={t.quickPlaceholder}
              enterKeyHint="send"
              disabled={busy}
              className="flex-1 min-w-0 w-full md:w-auto h-10 px-3 rounded-control bg-ground border border-transparent focus:border-brand focus:bg-surface focus:outline-none text-sm text-ink placeholder:text-faint"
            />
          )}

          <div className="flex items-center gap-1.5 w-full md:w-auto justify-end shrink-0">
            {recording ? (
              <>
                <Button variant="ghost" size="sm" onClick={cancelRecord}>
                  {t.cancelRecord}
                </Button>
                <Button variant="primary" size="sm" disabled={busy} onClick={toggleRecord}>
                  <IconSend className="w-3.5 h-3.5 rtl:rotate-180" />
                  <span>{t.stopRecord}</span>
                </Button>
              </>
            ) : (
              <>
                {canMic && (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={busy}
                    onClick={toggleRecord}
                    aria-label={t.record}
                    title={t.record}
                  >
                    <IconMic className="w-4 h-4" />
                    <span className="hidden md:inline">{t.record}</span>
                  </Button>
                )}

                {readsScreenshots && (
                  <>
                    <input
                      ref={fileRef}
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(e) => handleImageFile(e.target.files?.[0])}
                    />
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={busy}
                      onClick={() => fileRef.current?.click()}
                      aria-label={t.screenshot}
                      title={t.screenshot}
                    >
                      <IconCamera className="w-4 h-4" />
                      <span className="hidden md:inline">{t.screenshot}</span>
                    </Button>
                  </>
                )}

                {onOpenForm && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={onOpenForm}
                    title={t.addEntry}
                  >
                    <IconPlus className="w-4 h-4" />
                    <span className="hidden sm:inline">{t.newEntryTrigger}</span>
                  </Button>
                )}

                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  disabled={busy || !text.trim()}
                >
                  <IconSend className="w-3.5 h-3.5 rtl:rotate-180" />
                  <span>{busyMode === "reading" ? t.readingImage : busy ? t.sending : t.send}</span>
                </Button>
              </>
            )}
          </div>
        </form>
        {busy && (
          <div className="flex items-center gap-2 mt-1.5 px-1 text-xs font-medium text-brand" role="status">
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
                className="p-1 text-faint hover:text-ink pressable"
              >
                <IconClose />
              </button>
            </div>
          </div>
        )}
        <div className="hidden sm:flex items-center justify-between mt-1.5 px-1 text-[11px] text-faint">
          <span>{t.quickHint}</span>
        </div>
      </div>

      {replyBox && !suppressDuplicateReply && (
        <div className="flex items-start justify-between gap-3 px-4 py-2.5 rounded-panel border border-border bg-surface text-sm">
          <div className="min-w-0 flex-1 space-y-2">
            {replyBox.heard && (
              <div className="text-xs text-faint">
                «{replyBox.heard}»
              </div>
            )}
            {replyBox.entry && understood && !replyBox.undone ? (
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <span className="font-medium text-ink">{t.understoodLabel}</span>
                  <span>·</span>
                  <span>{t.tapToEdit}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => onEditEntry?.(replyBox.entry, "amount")}
                    className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-raised hover:bg-active text-xs font-semibold text-ink num pressable"
                    dir="ltr"
                  >
                    {egp(understood.amount_pt)} {t.egp}
                  </button>
                  {(understood.merchant || understood.note) && (
                    <button
                      type="button"
                      onClick={() => onEditEntry?.(replyBox.entry, understood.merchant ? "merchant" : "amount")}
                      className="inline-flex items-center h-7 px-2.5 rounded-control border border-border bg-surface hover:bg-raised text-xs font-medium text-ink pressable"
                    >
                      {tr(understood.merchant || understood.note)}
                    </button>
                  )}
                  {(understood.items || []).map((itemName, idx) => (
                    <button
                      key={`${itemName}-${idx}`}
                      type="button"
                      onClick={() => onEditEntry?.(replyBox.entry, "receipt")}
                      className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable"
                    >
                      {tr(itemName)}
                    </button>
                  ))}
                  {understood.time && (
                    <button
                      type="button"
                      onClick={() => onEditEntry?.(replyBox.entry, "time")}
                      className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted num pressable"
                      dir="ltr"
                    >
                      {understood.time}
                    </button>
                  )}
                  {(understood.account_name || understood.account) && (
                    <button
                      type="button"
                      onClick={() => onEditEntry?.(replyBox.entry, "account")}
                      className="inline-flex items-center h-7 px-2.5 rounded-control border border-rule bg-ground hover:bg-raised text-xs text-muted pressable"
                    >
                      {tr(understood.account_name || understood.account)}
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="space-y-2">
                {replyBox.text && <p className="text-ink whitespace-pre-line">{replyBox.text}</p>}
                {replyBox.question && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {renderQuestionControls(replyBox.question.type, replyBox.choices || [], replyBox.question)}
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {replyBox.undo?.run_id && (
              <Button variant="secondary" size="xs" onClick={() => handleUndo(replyBox.undo.run_id, replyBox.entry?.id)}>
                {t.undo}
              </Button>
            )}
            {replyBox.undone && <span className="text-xs text-muted">{t.undone}</span>}
            <button
              type="button"
              onClick={() => setReplyBox(null)}
              aria-label={t.close}
              className="p-1 text-faint hover:text-ink pressable"
            >
              <IconClose />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
