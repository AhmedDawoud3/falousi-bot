import { useRef, useState } from "react";
import { toast } from "sonner";
import { api, sendAudio, sendImage } from "../lib/api.js";
import { useLanguage } from "../lib/i18n.jsx";
import { shortId } from "../lib/money.js";
import { startWavRecording, supportsMicRecording } from "../lib/wav.js";
import { IconCamera, IconClose, IconMic, IconPlus, IconSend } from "./Icons.jsx";
import { Button } from "./ui.jsx";

export function QuickCapture({
  pending = "",
  pendingChoices = [],
  readsScreenshots = false,
  onOpenForm,
  onEditEntry,
  onAfterAction,
}) {
  const { lang, t, tr } = useLanguage();
  const [text, setText] = useState("");
  const [busyMode, setBusyMode] = useState("");
  const busy = Boolean(busyMode);
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const [replyBox, setReplyBox] = useState(null);

  const recorderRef = useRef(null);
  const fileRef = useRef(null);
  const canMic = supportsMicRecording();

  async function submitText(rawText) {
    const clean = String(rawText || "").trim();
    if (!clean || busy) return;
    setBusyMode("sending");
    try {
      const res = await api("message", {
        method: "POST",
        body: { id: shortId(), text: clean, lang },
      });
      setText("");
      if (res?.reply) {
        setReplyBox({ text: res.reply, undo: res.undo || null, entry: res.entry || null, choices: res.choices || [] });
      }
      onAfterAction?.(res);
    } catch {
      toast.error(t.chatUi.failed);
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
        const res = await sendAudio(blob, seconds);
        if (res?.reply) {
          setReplyBox({
            text: res.reply,
            heard: res.heard || "",
            undo: res.undo || null,
            entry: res.entry || null,
            choices: res.choices || [],
          });
        }
        onAfterAction?.(res);
      } catch {
        toast.error(t.chatUi.failed);
      } finally {
        setBusyMode("");
      }
      return;
    }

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
      if (res?.reply) {
        setReplyBox({ text: res.reply, undo: res.undo || null, entry: res.entry || null, choices: res.choices || [] });
      }
      onAfterAction?.(res);
    } catch (err) {
      toast.error(err?.message === "image" ? t.chatUi.imageInvalid : t.chatUi.imageFailed);
    } finally {
      setBusyMode("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function handleUndo(runId) {
    if (!runId) return;
    try {
      await api(`runs/${encodeURIComponent(runId)}/undo`, { method: "POST" });
      toast.success(t.undone);
      setReplyBox((prev) => (prev ? { ...prev, undo: null, undone: true } : null));
      onAfterAction?.();
    } catch {
      toast.error(t.chatUi.failed);
    }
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
            {pendingChoices.length > 0 ? (
              <>
                {pendingChoices.map((choice) => (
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
            ) : (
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
            )}
          </div>
        </div>
      )}

      <div className="bg-surface border border-border rounded-panel p-2.5 sm:px-3.5 sm:py-2.5">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitText(text);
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
              onChange={(e) => setText(e.target.value)}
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
        <div className="hidden sm:flex items-center justify-between mt-1.5 px-1 text-[11px] text-faint">
          <span>{t.quickHint}</span>
        </div>
      </div>

      {replyBox && (
        <div className="flex items-start justify-between gap-3 px-4 py-2.5 rounded-panel border border-border bg-surface text-sm">
          <div className="min-w-0 space-y-0.5">
            {replyBox.heard && (
              <div className="text-xs text-faint">
                «{replyBox.heard}»
              </div>
            )}
            <p className="text-ink whitespace-pre-line">{replyBox.text}</p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {replyBox.entry && onEditEntry && (
              <Button variant="secondary" size="xs" onClick={() => onEditEntry(replyBox.entry)}>
                {t.edit}
              </Button>
            )}
            {replyBox.undo?.run_id && (
              <Button variant="secondary" size="xs" onClick={() => handleUndo(replyBox.undo.run_id)}>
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
