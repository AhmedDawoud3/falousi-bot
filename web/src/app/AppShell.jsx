import clsx from "clsx";
import { useEffect, useState } from "react";
import { useCurrentUser } from "../auth/AuthContext.jsx";
import { useLanguage } from "../i18n/index.jsx";
import {
  BrandMark,
  IconClose,
  IconLogOut,
  IconMenu,
  IconMoon,
  IconPlus,
  IconSearch,
  IconSun,
  NAV_ICONS,
} from "../ui/Icons.jsx";
import { Badge } from "../ui/ui.jsx";

const BASE_NAV_GROUPS = [
  {
    key: "daily",
    titleKey: "navDaily",
    items: ["home", "entries", "categories", "charts"],
  },
  {
    key: "wealth",
    titleKey: "navWealth",
    items: ["planner", "investments", "people"],
  },
  {
    key: "system",
    titleKey: "navSystem",
    items: ["chat", "inbox", "import", "traces", "admin", "settings"],
  },
];

const ADMIN_ONLY_TABS = new Set(["traces", "admin"]);

const PHONE_DOCK_TABS = ["home", "entries", "planner", "chat"];

function NavItemButton({ id, active, count, onClick }) {
  const { t } = useLanguage();
  const Icon = NAV_ICONS[id];
  return (
    <button
      type="button"
      onClick={() => onClick(id)}
      aria-current={active ? "page" : undefined}
      className={clsx(
        "w-full flex items-center justify-between gap-2.5 h-9 px-2.5 rounded-control text-[13px] pressable text-start",
        active
          ? "bg-active text-ink font-medium"
          : "text-muted hover:bg-raised hover:text-ink font-normal",
      )}
    >
      <span className="inline-flex items-center gap-2.5 min-w-0">
        {Icon && <Icon className={clsx("w-4 h-4 shrink-0", active ? "text-ink" : "text-faint")} />}
        <span className="truncate">{t.nav[id]}</span>
      </span>
      {count > 0 && <Badge tone="brand">{count}</Badge>}
    </button>
  );
}

function SidebarContent({ activeTab, counts, onSelect, onOpenCommand }) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  const { currentUser, onSignOut } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const navGroups = BASE_NAV_GROUPS.map((g) => ({
    ...g,
    items: g.items.filter((id) => isSuperAdmin || !ADMIN_ONLY_TABS.has(id)),
  }));

  return (
    <div className="flex flex-col h-full py-4 px-3">
      <div className="flex items-center justify-between gap-2 px-2 pb-4 border-b border-rule">
        <div className="flex items-center gap-2.5 min-w-0">
          <BrandMark className="w-6 h-6 text-ink shrink-0" />
          <div className="min-w-0">
            <div className="text-[15px] font-bold text-ink leading-tight truncate">{t.brand}</div>
            <div className="text-[11px] text-faint truncate">{t.subtitle}</div>
          </div>
        </div>
      </div>

      <div className="py-3">
        <button
          type="button"
          onClick={onOpenCommand}
          className="w-full h-8 px-2.5 rounded-control border border-border bg-surface text-xs text-muted hover:text-ink hover:border-control flex items-center justify-between gap-2 pressable"
        >
          <span className="inline-flex items-center gap-2 truncate">
            <IconSearch className="w-3.5 h-3.5 text-faint shrink-0" />
            <span className="truncate">{t.nav.more}...</span>
          </span>
          <kbd className="text-[11px] num text-faint hidden sm:inline">⌘K</kbd>
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto space-y-5 pe-0.5 scroll-contain" aria-label={t.brand}>
        {navGroups.map((group) => (
          <div key={group.key}>
            <div className="px-2.5 pb-1.5 text-[11px] font-medium text-faint">
              {t[group.titleKey]}
            </div>
            <div className="space-y-0.5">
              {group.items.map((id) => (
                <NavItemButton
                  key={id}
                  id={id}
                  active={activeTab === id}
                  count={counts[id] || 0}
                  onClick={onSelect}
                />
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="pt-3 mt-3 border-t border-rule space-y-2 px-1">
        {currentUser && (
          <div className="flex items-center justify-between gap-2 text-xs text-muted px-1">
            <span className="truncate font-medium text-ink">
              {currentUser.handle
                ? `@${currentUser.handle}`
                : currentUser.display_name || currentUser.email}
            </span>
            {onSignOut && (
              <button
                type="button"
                onClick={onSignOut}
                title={t.authUi.signOut}
                className="text-faint hover:text-ink inline-flex items-center gap-1 shrink-0 pressable"
              >
                <IconLogOut className="w-3.5 h-3.5" />
                <span>{t.authUi.signOut}</span>
              </button>
            )}
          </div>
        )}
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setLang(lang === "ar" ? "en" : "ar")}
            className="h-8 px-2.5 rounded-control border border-border bg-surface text-xs font-medium text-muted hover:text-ink pressable"
          >
            {lang === "ar" ? "English" : "العربية"}
          </button>

          <button
            type="button"
            onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
            aria-label={t.themeLabel}
            title={t.themeLabel}
            className="h-8 w-8 rounded-control border border-border bg-surface inline-flex items-center justify-center text-muted hover:text-ink pressable"
          >
            {resolvedTheme === "dark" ? (
              <IconSun className="w-4 h-4" />
            ) : (
              <IconMoon className="w-4 h-4" />
            )}
          </button>
        </div>
      </div>
    </div>
  );
}

export function AppShell({
  activeTab,
  counts = {},
  onNavigate,
  onOpenCommand,
  onOpenNewEntry,
  children,
}) {
  const { t } = useLanguage();
  const [drawerOpen, setDrawerOpen] = useState(false);

  // biome-ignore lint/correctness/useExhaustiveDependencies: close mobile drawer when activeTab changes
  useEffect(() => {
    setDrawerOpen(false);
  }, [activeTab]);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  return (
    <div className="min-h-dvh bg-ground text-ink flex flex-col lg:flex-row">
      {/* Desktop Open-Plane Sticky Sidebar */}
      <aside className="hidden lg:block w-[236px] shrink-0 border-e border-border sticky top-0 h-dvh bg-ground">
        <SidebarContent
          activeTab={activeTab}
          counts={counts}
          onSelect={onNavigate}
          onOpenCommand={onOpenCommand}
        />
      </aside>

      {/* Mobile & Tablet Compact Header */}
      <header className="lg:hidden sticky top-0 z-30 h-[52px] pt-safe bg-ground/95 backdrop-blur-sm border-b border-border px-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            aria-label={t.nav.more}
            className="w-9 h-9 -ms-1.5 rounded-control inline-flex items-center justify-center text-ink hover:bg-raised pressable"
          >
            <IconMenu />
          </button>
          <div className="flex items-center gap-2 min-w-0">
            <BrandMark className="w-4 h-4 text-ink shrink-0" />
            <span className="text-sm font-semibold text-ink truncate">
              {t.nav[activeTab] || t.brand}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={onOpenNewEntry}
            aria-label={t.addEntry}
            className="h-8 px-2.5 rounded-control bg-primary text-on-primary text-xs font-medium inline-flex items-center gap-1 pressable"
          >
            <IconPlus className="w-3.5 h-3.5" />
            <span>{t.newEntryTrigger}</span>
          </button>
        </div>
      </header>

      {/* Mobile & Tablet Full Navigation Drawer */}
      {drawerOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden bg-black/55 flex"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDrawerOpen(false);
          }}
        >
          <div className="w-[272px] max-w-[82vw] h-dvh bg-ground border-e border-border relative flex flex-col">
            <button
              type="button"
              onClick={() => setDrawerOpen(false)}
              aria-label={t.close}
              className="absolute top-3.5 end-3 w-8 h-8 rounded-control inline-flex items-center justify-center text-muted hover:text-ink"
            >
              <IconClose />
            </button>
            <SidebarContent
              activeTab={activeTab}
              counts={counts}
              onSelect={(id) => {
                onNavigate(id);
                setDrawerOpen(false);
              }}
              onOpenCommand={() => {
                setDrawerOpen(false);
                onOpenCommand();
              }}
            />
          </div>
        </div>
      )}

      {/* Fluid Workspace Canvas */}
      <main className="flex-1 min-w-0 pb-24 md:pb-10">
        <div className="max-w-[1220px] mx-auto px-4 sm:px-6 lg:px-8 py-5 sm:py-7">{children}</div>
      </main>

      {/* Phone Bottom Dock */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-surface border-t border-border pb-safe px-2"
        aria-label={t.navDaily}
      >
        <div className="grid grid-cols-5 h-14 items-center">
          {PHONE_DOCK_TABS.map((id) => {
            const Icon = NAV_ICONS[id];
            const active = activeTab === id;
            const badge = counts[id] || 0;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onNavigate(id)}
                className={clsx(
                  "flex flex-col items-center justify-center gap-0.5 h-full relative pressable",
                  active ? "text-ink font-semibold" : "text-muted",
                )}
              >
                <span className="relative">
                  {Icon && <Icon className={clsx("w-4 h-4", active && "text-brand")} />}
                  {badge > 0 && (
                    <span className="absolute -top-1 -end-2 w-2 h-2 rounded-full bg-brand" />
                  )}
                </span>
                <span className="text-[11px] truncate max-w-[64px]">{t.nav[id]}</span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="flex flex-col items-center justify-center gap-0.5 h-full text-muted pressable"
          >
            <IconMenu className="w-4 h-4" />
            <span className="text-[11px]">{t.nav.more}</span>
          </button>
        </div>
      </nav>
    </div>
  );
}
