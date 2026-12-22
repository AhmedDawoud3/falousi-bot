import { type KeyboardEvent, type RefObject, useMemo, useState } from "react";
import { useLanguage } from "@/i18n";
import type { Friend } from "@/types/domain";
import { IconCamera, IconMic, IconPlus, IconSend } from "@/ui/Icons";
import { Button } from "@/ui/ui";

const MENTION_MATCH_RE = /(?:^|\s)@([a-zA-Z0-9_\u0600-\u06FF]*)$/;

export interface QuickCaptureFormProps {
  recording: boolean;
  recSeconds: number;
  text: string;
  friends?: Friend[];
  onUpdateText: (val: string) => void;
  busy: boolean;
  busyMode: string;
  readsScreenshots: boolean;
  canMic: boolean;
  fileRef: RefObject<HTMLInputElement>;
  onImageFile: (file?: File | null) => void;
  onSubmitText: (raw: string, opts?: { fromInput?: boolean }) => void;
  onToggleRecord: () => void;
  onCancelRecord: () => void;
  onOpenForm?: () => void;
}

export function QuickCaptureForm({
  recording,
  recSeconds,
  text,
  friends = [],
  onUpdateText,
  busy,
  busyMode,
  readsScreenshots,
  canMic,
  fileRef,
  onImageFile,
  onSubmitText,
  onToggleRecord,
  onCancelRecord,
  onOpenForm,
}: QuickCaptureFormProps) {
  const { t } = useLanguage();
  const [mentionIdx, setMentionIdx] = useState(0);
  const [mentionDismissedFor, setMentionDismissedFor] = useState("");

  const mentionMatch = useMemo(() => {
    if (!friends.length || recording) return null;
    const m = String(text || "").match(MENTION_MATCH_RE);
    if (!m) return null;
    const query = m[1].toLowerCase();
    const list = friends
      .filter((f) => {
        const handle = String(f.handle || "").toLowerCase();
        const name = String(f.display_name || "").toLowerCase();
        return !query || handle.includes(query) || name.includes(query);
      })
      .slice(0, 5);
    return list.length > 0 ? { token: m[1], start: text.length - m[1].length - 1, list } : null;
  }, [friends, recording, text]);

  const showMentions = Boolean(mentionMatch && mentionDismissedFor !== text);
  const activeIdx =
    showMentions && mentionMatch ? Math.min(mentionIdx, mentionMatch.list.length - 1) : 0;

  function applyMention(friend?: Friend) {
    if (!mentionMatch || !friend?.handle) return;
    const next = `${text.slice(0, mentionMatch.start)}@${friend.handle} `;
    setMentionDismissedFor("");
    setMentionIdx(0);
    onUpdateText(next);
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (!showMentions || !mentionMatch) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setMentionIdx((prev) => (prev + 1) % mentionMatch.list.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setMentionIdx((prev) => (prev - 1 + mentionMatch.list.length) % mentionMatch.list.length);
    } else if (e.key === "Tab" || e.key === "Enter") {
      e.preventDefault();
      applyMention(mentionMatch.list[activeIdx]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      setMentionDismissedFor(text);
    }
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (showMentions) return;
        onSubmitText(text, { fromInput: true });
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
        <div className="relative flex-1 min-w-0 w-full md:w-auto">
          <input
            type="text"
            value={text}
            onChange={(e) => {
              setMentionDismissedFor("");
              setMentionIdx(0);
              onUpdateText(e.target.value);
            }}
            onKeyDown={handleKeyDown}
            onPaste={(e) => {
              if (!readsScreenshots) return;
              const file = Array.from(e.clipboardData?.files || []).find((f) =>
                f.type.startsWith("image/"),
              );
              if (file) {
                e.preventDefault();
                onImageFile(file);
              }
            }}
            placeholder={t.quickPlaceholder}
            enterKeyHint="send"
            disabled={busy}
            className="w-full h-10 px-3 rounded-control bg-ground border border-transparent focus:border-brand focus:bg-surface focus:outline-none text-sm text-ink placeholder:text-faint transition-colors"
          />
          {showMentions && mentionMatch && (
            <div
              role="listbox"
              aria-label={t.friendsUi.title}
              className="absolute start-0 end-0 top-11 z-40 rounded-panel border border-border bg-elevated py-1 shadow-float"
            >
              {mentionMatch.list.map((fr, idx) => (
                <button
                  key={String(fr.friend_id || fr.handle || idx)}
                  type="button"
                  role="option"
                  aria-selected={idx === activeIdx}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    applyMention(fr);
                  }}
                  className={`w-full px-3 py-1.5 flex items-center justify-between gap-2 text-start text-sm cursor-pointer ${
                    idx === activeIdx ? "bg-raised text-ink" : "text-muted hover:bg-raised/60"
                  }`}
                >
                  <span className="font-medium text-ink truncate">
                    {fr.display_name || fr.handle}
                  </span>
                  <span className="text-xs font-mono text-brand shrink-0" dir="ltr">
                    @{fr.handle}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex items-center gap-1.5 w-full md:w-auto justify-end shrink-0">
        {recording ? (
          <>
            <Button variant="ghost" size="sm" onClick={onCancelRecord}>
              {t.cancelRecord}
            </Button>
            <Button variant="primary" size="sm" disabled={busy} onClick={onToggleRecord}>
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
                onClick={onToggleRecord}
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
                  onChange={(e) => onImageFile(e.target.files?.[0])}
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
              <Button variant="secondary" size="sm" onClick={onOpenForm} title={t.addEntry}>
                <IconPlus className="w-4 h-4" />
                <span className="hidden sm:inline">{t.newEntryTrigger}</span>
              </Button>
            )}

            <Button type="submit" variant="primary" size="sm" disabled={busy || !text.trim()}>
              <IconSend className="w-3.5 h-3.5 rtl:rotate-180" />
              <span>{busyMode === "reading" ? t.readingImage : busy ? t.sending : t.send}</span>
            </Button>
          </>
        )}
      </div>
    </form>
  );
}
