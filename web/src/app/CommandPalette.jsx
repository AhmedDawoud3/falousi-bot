import { Command } from "cmdk";
import { useEffect } from "react";
import { useCurrentUser } from "../auth/AuthContext.jsx";
import { useLanguage } from "../i18n/index.jsx";
import { IconDownload, IconMoon, IconPlus, IconSun, NAV_ICONS } from "../ui/Icons.jsx";

const ALL_PAGES = [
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

const ADMIN_ONLY = new Set(["traces", "admin"]);

export function CommandPalette({ open, onOpenChange, onNavigate, onOpenNewEntry }) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  const { currentUser } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const pages = ALL_PAGES.filter((p) => isSuperAdmin || !ADMIN_ONLY.has(p));

  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      } else if (e.key === "Escape" && open) {
        onOpenChange(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onOpenChange]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/55 flex items-start justify-center pt-[14vh] px-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onOpenChange(false);
      }}
    >
      <div
        className="w-full max-w-lg rounded-panel border border-border bg-surface overflow-hidden"
        style={{ boxShadow: "var(--shadow-float)" }}
      >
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
                    <span className="text-[11px] text-faint num">{page}</span>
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
                  setLang(lang === "ar" ? "en" : "ar");
                  onOpenChange(false);
                }}
              >
                <span className="inline-flex items-center gap-2.5">
                  <span className="w-4 text-center text-[11px] font-semibold text-muted">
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
      </div>
    </div>
  );
}
