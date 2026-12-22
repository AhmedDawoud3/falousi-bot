import type { FormEvent, MouseEvent } from "react";
import { useLanguage } from "@/i18n";
import { IconAlertTriangle, IconDownload, IconSend, IconSliders, IconTrash } from "@/ui/Icons";
import { Button, Field, Input, Sheet, Textarea } from "@/ui/ui";
import { SettingsRow } from "./SettingsRow";

export interface LearnedLesson {
  key: string;
  note?: string;
  was?: string;
  category?: string;
  kind?: string;
  count?: number;
}

export interface LearnedNote {
  id: string;
  text: string;
}

export interface SettingsSystemRowsProps {
  isSuperAdmin?: boolean;
  profile: string;
  setProfile: (value: string) => void;
  saveGeneral: (patch: Record<string, unknown>) => void;
  lessons: LearnedLesson[];
  notes: LearnedNote[];
  forgetLesson: (key: string) => void;
  forgetNote: (id: string) => void;
  sendBackupNow: () => void;
  sendingBackup: boolean;
  handleBackupClick: (e: MouseEvent<HTMLAnchorElement>) => void;
  setNukeConfirm: (value: string) => void;
  nukeOpen: boolean;
  setNukeOpen: (open: boolean) => void;
  nukeConfirm: string;
  nuking: boolean;
  executeNuke: (e: FormEvent<HTMLFormElement>) => void;
}

export function SettingsSystemRows({
  isSuperAdmin = false,
  profile,
  setProfile,
  saveGeneral,
  lessons,
  notes,
  forgetLesson,
  forgetNote,
  sendBackupNow,
  sendingBackup,
  handleBackupClick,
  setNukeConfirm,
  nukeOpen,
  setNukeOpen,
  nukeConfirm,
  nuking,
  executeNuke,
}: SettingsSystemRowsProps) {
  const { t, tr } = useLanguage();
  return (
    <>
      <SettingsRow title={t.profile} description={t.profileDesc}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveGeneral({ profile });
          }}
          className="space-y-3"
        >
          <Textarea
            rows={4}
            value={profile}
            onChange={(e) => setProfile(e.target.value)}
            placeholder={t.plannerUi.profileText}
          />
          <div className="flex justify-end">
            <Button type="submit" variant="primary" size="sm">
              {t.save}
            </Button>
          </div>
        </form>
      </SettingsRow>

      <SettingsRow title={t.learned} description={t.learnedDesc}>
        <div className="space-y-4">
          <div>
            <div className="text-xs font-medium text-muted mb-2">{t.learnedLessons}</div>
            {lessons.length > 0 ? (
              <div className="divide-y divide-rule text-xs">
                {lessons.map((les) => (
                  <div key={les.key} className="py-2 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <span className="font-medium text-ink">{tr(les.note || les.was)}</span>
                      <span
                        className="text-faint mx-1.5 inline-block rtl:rotate-180"
                        aria-hidden="true"
                      >
                        →
                      </span>
                      <span className="text-brand">{tr(les.category || les.kind)}</span>
                      <span className="text-faint ms-2 num">
                        ({les.count} {t.learnedTimes})
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => forgetLesson(les.key)}
                      className="text-faint hover:text-negative shrink-0"
                    >
                      {t.forget}
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-faint">{t.learnedEmpty}</p>
            )}
          </div>

          <div className="pt-3 border-t border-rule">
            <div className="text-xs font-medium text-muted mb-2">{t.learnedNotes}</div>
            {notes.length > 0 ? (
              <div className="divide-y divide-rule text-xs">
                {notes.map((n) => (
                  <div key={n.id} className="py-2 flex items-center justify-between gap-3">
                    <span className="text-ink">{tr(n.text)}</span>
                    <button
                      type="button"
                      onClick={() => forgetNote(n.id)}
                      className="text-faint hover:text-negative shrink-0"
                    >
                      {t.forget}
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-faint">{t.noNotes}</p>
            )}
          </div>
        </div>
      </SettingsRow>

      <SettingsRow
        title={t.memoryRulesUi.settingsShortcutTitle}
        description={t.memoryRulesUi.settingsShortcutDesc}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted min-w-0 flex-1">
            {t.memoryRulesUi.settingsShortcutDesc}
          </p>
          <a
            href="#categories"
            className="inline-flex items-center gap-1.5 h-9 px-3 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised pressable shrink-0"
          >
            <IconSliders className="w-4 h-4 text-brand" />
            <span>{t.memoryRulesUi.settingsShortcutBtn}</span>
          </a>
        </div>
      </SettingsRow>

      {isSuperAdmin && (
        <SettingsRow title={t.backupUi.title} description={t.backupUi.desc}>
          <div className="flex flex-wrap items-center gap-2.5">
            <Button variant="secondary" onClick={sendBackupNow} disabled={sendingBackup}>
              <IconSend className="w-4 h-4" />
              <span>{sendingBackup ? t.backupUi.sending : t.backupUi.sendNow}</span>
            </Button>
            <a
              href="/api/backup"
              download
              onClick={handleBackupClick}
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised pressable"
            >
              <IconDownload className="w-4 h-4" />
              <span>{t.backupUi.download}</span>
            </a>
          </div>
        </SettingsRow>
      )}

      <SettingsRow
        title={t.nukeUi.title}
        description={t.nukeUi.desc}
        panelClassName="border-negative/35"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-2.5 min-w-0">
            <IconAlertTriangle className="w-4 h-4 text-negative shrink-0 mt-0.5" />
            <p className="text-xs text-muted leading-relaxed">{t.nukeUi.warning}</p>
          </div>
          <Button
            variant="danger"
            onClick={() => {
              setNukeConfirm("");
              setNukeOpen(true);
            }}
            className="w-full sm:w-auto shrink-0"
          >
            <IconTrash className="w-4 h-4" />
            <span>{t.nukeUi.button}</span>
          </Button>
        </div>
      </SettingsRow>

      <Sheet
        open={nukeOpen}
        onClose={() => !nuking && setNukeOpen(false)}
        title={t.nukeUi.modalTitle}
        subtitle={t.nukeUi.modalSubtitle}
        footer={
          <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
            <Button
              variant="secondary"
              onClick={() => setNukeOpen(false)}
              disabled={nuking}
              className="w-full sm:w-auto"
            >
              {t.cancel}
            </Button>
            <Button
              type="submit"
              form="nuke-reset-form"
              variant="danger"
              disabled={nuking || nukeConfirm.trim().toUpperCase() !== "RESET"}
              className="w-full sm:w-auto"
            >
              <IconTrash className="w-4 h-4" />
              <span>{nuking ? t.nukeUi.wiping : t.nukeUi.execute}</span>
            </Button>
          </div>
        }
      >
        <form id="nuke-reset-form" onSubmit={executeNuke} className="space-y-4">
          <div className="rounded-control border border-negative/30 bg-negative-soft/60 p-3.5 flex items-start gap-2.5">
            <IconAlertTriangle className="w-4 h-4 text-negative-ink shrink-0 mt-0.5" />
            <p className="text-xs text-negative-ink leading-relaxed">{t.nukeUi.warning}</p>
          </div>

          {isSuperAdmin && (
            <div className="rounded-control border border-border bg-raised/50 p-3.5 flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-muted">{t.nukeUi.backupHint}</span>
              <a
                href="/api/backup"
                download
                onClick={handleBackupClick}
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-control border border-control bg-surface text-xs font-medium text-ink hover:bg-raised pressable"
              >
                <IconDownload className="w-3.5 h-3.5" />
                <span>{t.nukeUi.downloadBackup}</span>
              </a>
            </div>
          )}

          <Field
            label={
              <span>
                {t.nukeUi.confirmLabel}{" "}
                <code
                  dir="ltr"
                  className="font-mono text-xs px-1.5 py-0.5 rounded bg-raised border border-border text-ink"
                >
                  RESET
                </code>
              </span>
            }
          >
            <Input
              dir="ltr"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              value={nukeConfirm}
              onChange={(e) => setNukeConfirm(e.target.value)}
              placeholder={t.nukeUi.confirmPlaceholder}
              className="font-mono tracking-wider uppercase text-base sm:text-sm"
            />
          </Field>
        </form>
      </Sheet>
    </>
  );
}
