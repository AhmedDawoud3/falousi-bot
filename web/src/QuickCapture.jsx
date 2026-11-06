import { useEffect, useRef, useState } from "react";
import { Command } from "cmdk";
import { toast } from "sonner";
import clsx from "clsx";
import { EntryForm } from "./EntryForm.jsx";
import { useLanguage } from "./i18n.jsx";
import { api, notifyDataChanged, sendAudio, sendImage, shortId } from "./lib.js";
import { Badge, Button, Icon, Sheet } from "./ui.jsx";

export function QuickCapture({
  meta,
  onRefresh,
  openEntrySheet,
  setOpenEntrySheet,
  variant = "desktop",
}) {
  const { lang, t, tr } = useLanguage();
  const [text, setText] = useState("");
  const [reply, setReply] = useState("");
  const [undoRun, setUndoRun] = useState(null); // a chat answer that changed entries can be undone from here
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recSeconds, setRecSeconds] = useState(0);
  const inputRef = useRef(null);
  const recorderRef = useRef(null);
  const timerRef = useRef(null);

  useEffect(() => {
    if (variant !== "desktop") return;
    function onKey(e) {
      if (
        e.key === "/" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)
      ) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [variant]);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, []);

  async function sendText(value) {
    const clean = value.trim();
    if (!clean || busy) return;
    setBusy(true);
    try {
      const answer = await api("message", {
        method: "POST",
        body: { id: shortId(), text: clean, lang },
      });
      setText("");
      setUndoRun(answer.undo?.run_id || null);
      if (answer.reply) {
        setReply(answer.reply);
        toast.success(answer.reply);
      }
      notifyDataChanged();
      onRefresh?.();
    } catch (err) {
      toast.error(err?.message || "Failed");
    } finally {
      setBusy(false);
    }
  }

  async function undoChange() {
    const id = undoRun;
    setUndoRun(null);
    try {
      await api(`runs/${id}/undo`, { method: "POST" });
      toast.success(t.undone);
      notifyDataChanged();
      onRefresh?.();
    } catch (err) {
      toast.error(err?.message || "Failed");
    }
  }

  async function toggleRecord() {
    if (recording && recorderRef.current) {
      setRecording(false);
      if (timerRef.current) clearInterval(timerRef.current);
      setBusy(true);
      try {
        const { blob, seconds } = await recorderRef.current.stop();
        const answer = await sendAudio(blob, seconds);
        setUndoRun(answer.undo?.run_id || null);
        if (answer.reply) {
          setReply(answer.reply);
          toast.success(answer.reply);
        }
        onRefresh?.();
      } catch (err) {
        toast.error(err?.message || "Audio failed");
      } finally {
        setBusy(false);
        setRecSeconds(0);
      }
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const context = new AudioCtx();
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(4096, 1, 1);
      const chunks = [];
      const started = Date.now();
      processor.onaudioprocess = (event) => {
        chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(context.destination);
      recorderRef.current = {
        stop: async () => {
          processor.disconnect();
          source.disconnect();
          stream.getTracks().forEach((track) => track.stop());
          const sampleRate = context.sampleRate;
          await context.close();
          return {
            blob: pcmWav(chunks, sampleRate, 16000),
            seconds: Math.max(1, (Date.now() - started) / 1000),
          };
        },
      };
      setRecSeconds(0);
      setRecording(true);
      timerRef.current = setInterval(() => {
        setRecSeconds((s) => s + 1);
      }, 1000);
    } catch {
      toast.error("Microphone permission denied");
    }
  }

  async function pickScreenshot(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy(true);
    try {
      const answer = await sendImage(file);
      setUndoRun(null);
      if (answer.reply) {
        setReply(answer.reply);
        toast.success(answer.reply);
      }
      onRefresh?.();
    } catch (err) {
      toast.error(err?.message || "Image failed");
    } finally {
      setBusy(false);
    }
  }

  const pending = meta?.pending || "";

  return (
    <div
      className={clsx(
        variant === "mobile"
          ? "bg-surface border-t border-line px-3 py-2"
          : "bg-surface border border-line rounded-lg p-2.5"
      )}
    >
      {pending && (
        <div className="mb-2 px-3 py-2 rounded-md bg-wait-soft border border-wait/30 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <Badge tone="wait">{t.pendingTitle}</Badge>
            <p className="text-xs font-medium text-ink truncate">{tr(pending)}</p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <Button size="xs" variant="brand" disabled={busy} onClick={() => sendText(lang === "en" ? "yes" : "أيوه")}>
              <Icon name="check" className="w-3.5 h-3.5" />
              {t.yes}
            </Button>
            <Button size="xs" variant="secondary" disabled={busy} onClick={() => sendText(lang === "en" ? "no" : "لأ")}>
              <Icon name="x" className="w-3.5 h-3.5" />
              {t.no}
            </Button>
          </div>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendText(text);
        }}
        className="flex items-center gap-1.5"
      >
        <div className="relative flex-1 min-w-0">
          <input
            ref={inputRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={t.quickPlaceholder}
            enterKeyHint="send"
            disabled={busy || recording}
            className="w-full h-9 px-3 rounded-md bg-raised border border-control text-[13px] text-ink placeholder:text-faint focus:border-ink focus:bg-surface transition-colors"
          />
          {variant === "desktop" && !text && (
            <kbd className="hidden lg:inline-flex items-center px-1.5 py-0.5 text-xs num text-faint bg-surface border border-line rounded absolute end-2 top-1/2 -translate-y-1/2 pointer-events-none">
              /
            </kbd>
          )}
        </div>

        <Button type="submit" size="md" disabled={busy || !text.trim()}>
          {busy ? t.sending : t.send}
        </Button>

        <Button
          variant={recording ? "danger" : "secondary"}
          size="md"
          disabled={busy}
          onClick={toggleRecord}
          title={recording ? t.stopRecord : t.record}
        >
          <Icon name={recording ? "stop" : "mic"} className="w-4 h-4" />
          <span className="hidden sm:inline">
            {recording ? `${t.stopRecord} (${recSeconds}s)` : t.record}
          </span>
          {recording && <span className="sm:hidden num text-xs">{recSeconds}s</span>}
        </Button>

        {meta?.reads_screenshots !== false && (
          <label
            className={clsx(
              "pressable h-9 px-3 rounded-md border border-control bg-surface text-ink text-[13px] font-medium inline-flex items-center justify-center gap-1.5 cursor-pointer hover-surface shrink-0",
              busy && "opacity-45 pointer-events-none"
            )}
            title={t.screenshot}
          >
            <Icon name="camera" className="w-4 h-4" />
            <span className="hidden sm:inline">{t.screenshot}</span>
            <input
              type="file"
              accept="image/*"
              className="hidden"
              disabled={busy}
              onChange={pickScreenshot}
            />
          </label>
        )}

        <Button
          variant="secondary"
          size="md"
          onClick={() => setOpenEntrySheet(true)}
          title={t.addEntry}
        >
          <Icon name="plus" className="w-4 h-4" />
          <span className="hidden md:inline">{t.newEntryTrigger}</span>
        </Button>
      </form>

      {reply && !pending && (
        <div className="mt-2 px-3 py-1.5 rounded bg-raised border border-rule flex items-center justify-between gap-2 text-xs text-ink">
          <p className="whitespace-pre-line leading-relaxed">{tr(reply)}</p>
          {undoRun && (
            <Button variant="secondary" size="xs" onClick={undoChange} className="shrink-0">
              {t.undo}
            </Button>
          )}
          <button
            type="button"
            onClick={() => {
              setReply("");
              setUndoRun(null);
            }}
            aria-label={t.close}
            className="text-faint hover:text-ink p-0.5 shrink-0"
          >
            <Icon name="x" className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {variant === "desktop" && (
        <Sheet
          open={openEntrySheet}
          onClose={() => setOpenEntrySheet(false)}
          title={t.addEntry}
          subtitle={t.subtitle}
        >
          <EntryForm
            accounts={meta?.accounts || []}
            categories={meta?.categories || []}
            people={meta?.people || []}
            onDone={() => {
              setOpenEntrySheet(false);
              onRefresh?.();
            }}
            onCancel={() => setOpenEntrySheet(false)}
          />
        </Sheet>
      )}
    </div>
  );
}

export function CommandMenu({
  open,
  setOpen,
  onNavigate,
  onOpenEntry,
  currentMonth,
}) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();

  useEffect(() => {
    function onKeyDown(e) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((prev) => !prev);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [setOpen]);

  if (!open) return null;

  const views = [
    "chat",
    "home",
    "entries",
    "charts",
    "planner",
    "investments",
    "people",
    "inbox",
    "settings",
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[14vh] px-4">
      <div className="fixed inset-0 bg-black/50" onClick={() => setOpen(false)} />
      <div className="relative z-10 w-full max-w-lg bg-surface border border-line rounded-lg overflow-hidden">
        <Command label="Command Menu">
          <div className="flex items-center gap-2 px-3 border-b border-line">
            <Icon name="search" className="w-4 h-4 text-muted shrink-0" />
            <Command.Input
              autoFocus
              placeholder={t.commandPlaceholder}
              className="h-11 bg-transparent text-sm text-ink placeholder:text-faint"
            />
            <kbd className="text-xs num px-1.5 py-0.5 rounded bg-raised border border-line text-faint">
              ESC
            </kbd>
          </div>
          <Command.List className="max-h-80 overflow-y-auto p-2">
            <Command.Empty className="py-6 text-center text-xs text-muted">
              {t.noMatches}
            </Command.Empty>
            <Command.Group heading={t.commandNav}>
              {views.map((view) => (
                <Command.Item
                  key={view}
                  value={`${view} ${t.nav[view]} ${t.navDesc[view]}`}
                  onSelect={() => {
                    onNavigate(view);
                    setOpen(false);
                  }}
                >
                  <div className="flex items-center gap-2.5">
                    <Icon name={view} className="w-4 h-4 text-muted" />
                    <div>
                      <div className="font-medium text-ink">{t.nav[view]}</div>
                      <div className="text-xs text-faint">{t.navDesc[view]}</div>
                    </div>
                  </div>
                </Command.Item>
              ))}
            </Command.Group>
            <Command.Group heading={t.commandActions}>
              <Command.Item
                value="new entry add expense تفصيل عملية"
                onSelect={() => {
                  setOpen(false);
                  onOpenEntry();
                }}
              >
                <div className="flex items-center gap-2.5">
                  <Icon name="plus" className="w-4 h-4 text-brand" />
                  <span>{t.commandOpenEntry}</span>
                </div>
              </Command.Item>
              <Command.Item
                value="theme dark light مظهر ليلي نهاري"
                onSelect={() => {
                  setTheme(resolvedTheme === "dark" ? "light" : "dark");
                  setOpen(false);
                }}
              >
                <div className="flex items-center gap-2.5">
                  <Icon
                    name={resolvedTheme === "dark" ? "sun" : "moon"}
                    className="w-4 h-4 text-muted"
                  />
                  <span>{t.commandToggleTheme}</span>
                </div>
              </Command.Item>
              <Command.Item
                value="language arabic english لغة عربي انجليزي"
                onSelect={() => {
                  setLang(lang === "ar" ? "en" : "ar");
                  setOpen(false);
                }}
              >
                <div className="flex items-center gap-2.5">
                  <Icon name="globe" className="w-4 h-4 text-muted" />
                  <span>{t.commandToggleLang}</span>
                </div>
              </Command.Item>
              <Command.Item
                value="export csv download تصدير"
                onSelect={() => {
                  setOpen(false);
                  window.location.href = `/api/export?month=${encodeURIComponent(currentMonth || "all")}`;
                }}
              >
                <div className="flex items-center gap-2.5">
                  <Icon name="download" className="w-4 h-4 text-muted" />
                  <span>{t.commandExportCsv}</span>
                </div>
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  );
}

function pcmWav(chunks, inputRate, targetRate) {
  const total = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const samples = new Float32Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    samples.set(chunk, offset);
    offset += chunk.length;
  }
  const ratio = inputRate / targetRate;
  const length = Math.max(1, Math.round(samples.length / ratio));
  const buffer = new ArrayBuffer(44 + length * 2);
  const view = new DataView(buffer);
  const write = (pos, str) => {
    for (let index = 0; index < str.length; index += 1) {
      view.setUint8(pos + index, str.charCodeAt(index));
    }
  };
  write(0, "RIFF");
  view.setUint32(4, 36 + length * 2, true);
  write(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, "data");
  view.setUint32(40, length * 2, true);
  for (let index = 0; index < length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[Math.floor(index * ratio)] || 0));
    view.setInt16(44 + index * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}
