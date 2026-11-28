import { useLanguage } from "../i18n/index.jsx";
import { IconCamera, IconMic, IconPlus, IconSend } from "../ui/Icons.jsx";
import { Button } from "../ui/ui.jsx";

export function QuickCaptureForm({
  recording,
  recSeconds,
  text,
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
}) {
  const { t } = useLanguage();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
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
        <input
          type="text"
          value={text}
          onChange={(e) => onUpdateText(e.target.value)}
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
          className="flex-1 min-w-0 w-full md:w-auto h-10 px-3 rounded-control bg-ground border border-transparent focus:border-brand focus:bg-surface focus:outline-none text-sm text-ink placeholder:text-faint"
        />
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
