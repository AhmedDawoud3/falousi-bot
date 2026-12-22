import { Command } from "cmdk";
import { useCurrentUser } from "@/auth/AuthContext";
import { Dialog, DialogContent } from "@/components/ui";
import { useLanguage } from "@/i18n";
import type { TabId } from "@/types/domain";
import { IconDownload, IconMoon, IconPlus, IconSun, NAV_ICONS } from "@/ui/Icons";

const ALL_PAGES: TabId[] = [
  "home",
  "entries",
  "categories",
  "charts",
  "planner",
  "investments",
  "people",
  "chat",
  "inbox",
  "import",
  "traces",
  "admin",
  "settings",
];

const ADMIN_ONLY = new Set<string>(["traces", "admin"]);

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onNavigate: (tab: TabId) => void;
  onOpenNewEntry?: () => void;
}

export function CommandPalette({
  open,
  onOpenChange,
  onNavigate,
  onOpenNewEntry,
}: CommandPaletteProps) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const pages = ALL_PAGES.filter((p) => isSuperAdmin || !ADMIN_ONLY.has(p));

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="md" className="overflow-hidden p-0 sm:max-w-lg sm:-translate-y-12">
        <Command label={t.commandPlaceholder}>
          <div className="border-b border-border px-3.5 py-2.5">
            <Command.Input
              placeholder={t.commandPlaceholder}
              autoFocus
              className="w-full bg-transparent text-sm text-ink placeholder:text-faint focus:outline-none"
            />
          </div>
          <Command.List className="max-h-[340px] overflow-y-auto p-2 scroll-contain">
            <Command.Empty className="py-8 text-center text-xs text-faint">
              {t.noMatches}
            </Command.Empty>

            <Command.Group heading={t.commandNav}>
              {pages.map((page) => {
                const Icon = NAV_ICONS[page];
                return (
                  <Command.Item
                    key={page}
                    value={`${t.nav[page]} ${page}`}
                    onSelect={() => {
                      onNavigate(page);
                      onOpenChange(false);
                    }}
                  >
                    <span className="inline-flex items-center gap-2.5">
                      {Icon && <Icon className="w-4 h-4 text-muted" />}
                      <span>{t.nav[page]}</span>
                    </span>
                    <span className="text-xs text-faint num">{page}</span>
                  </Command.Item>
                );
              })}
            </Command.Group>

            <Command.Group heading={t.commandActions}>
              <Command.Item
                value={t.commandOpenEntry}
                onSelect={() => {
                  onOpenChange(false);
                  onOpenNewEntry?.();
                }}
              >
                <span className="inline-flex items-center gap-2.5">
                  <IconPlus className="w-4 h-4 text-muted" />
                  <span>{t.commandOpenEntry}</span>
                </span>
              </Command.Item>

              <Command.Item
                value={t.commandToggleTheme}
                onSelect={() => {
                  setTheme(resolvedTheme === "dark" ? "light" : "dark");
                  onOpenChange(false);
                }}
              >
                <span className="inline-flex items-center gap-2.5">
                  {resolvedTheme === "dark" ? (
                    <IconSun className="w-4 h-4 text-muted" />
                  ) : (
                    <IconMoon className="w-4 h-4 text-muted" />
                  )}
                  <span>{t.commandToggleTheme}</span>
                </span>
              </Command.Item>

              <Command.Item
                value={t.commandToggleLang}
                onSelect={() => {
                  void setLang(lang === "ar" ? "en" : "ar");
                  onOpenChange(false);
                }}
              >
                <span className="inline-flex items-center gap-2.5">
                  <span className="w-4 text-center text-xs font-semibold text-muted">
                    {lang === "ar" ? "EN" : "AR"}
                  </span>
                  <span>{t.commandToggleLang}</span>
                </span>
              </Command.Item>

              <Command.Item
                value={t.commandExportCsv}
                onSelect={() => {
                  window.location.href = "/api/export?month=all";
                  onOpenChange(false);
                }}
              >
                <span className="inline-flex items-center gap-2.5">
                  <IconDownload className="w-4 h-4 text-muted" />
                  <span>{t.commandExportCsv}</span>
                </span>
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
