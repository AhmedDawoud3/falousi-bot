import { type ReactNode, useEffect, useState } from "react";
import { useCurrentUser } from "@/auth/AuthContext";
import { SlidingPill } from "@/components/aceternity";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui";
import { useLanguage } from "@/i18n";
import { cn } from "@/lib/utils";
import type { TabId } from "@/types/domain";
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
} from "@/ui/Icons";
import { Badge } from "@/ui/ui";

const MAIN_NAV_GROUPS: Array<{ key: string; titleKey: string; items: TabId[] }> = [
  { key: "core", titleKey: "navCore", items: ["home", "entries", "charts", "planner"] },
  {
    key: "organize",
    titleKey: "navOrganize",
    items: ["categories", "investments", "people", "chat"],
  },
];

const UTILITY_ITEMS: TabId[] = ["inbox", "import", "traces", "admin", "settings"];
const ADMIN_ONLY_TABS = new Set<string>(["traces", "admin"]);

export type NavCounts = Partial<Record<TabId, number>>;

interface NavItemButtonProps {
  id: TabId;
  active: boolean;
  count: number;
  onClick: (id: TabId) => void;
  onPrefetch?: (id: TabId) => void;
  compact?: boolean;
  pillGroup: string;
}

function NavItemButton({
  id,
  active,
  count,
  onClick,
  onPrefetch,
  compact = false,
  pillGroup,
}: NavItemButtonProps) {
  const { t } = useLanguage();
  const Icon = NAV_ICONS[id];
  const triggerPrefetch = () => onPrefetch?.(id);
  return (
    <button
      type="button"
      onClick={() => onClick(id)}
      onMouseEnter={triggerPrefetch}
      onFocus={triggerPrefetch}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative w-full flex items-center justify-between gap-2.5 px-2.5 rounded-control pressable text-start cursor-pointer transition-colors",
        compact ? "h-8 text-xs" : "h-9 text-[13px]",
        active
          ? "text-ink font-medium"
          : "text-muted hover:bg-raised/70 hover:text-ink font-normal",
      )}
    >
      {active && (
        <SlidingPill
          layoutId={`nav-pill-${pillGroup}`}
          className="inset-0 rounded-control bg-active border border-border/70"
        />
      )}
      <span className="relative z-[1] inline-flex items-center gap-2.5 min-w-0">
        {Icon && (
          <Icon
            className={cn(
              compact ? "w-3.5 h-3.5" : "w-4 h-4",
              "shrink-0",
              active ? "text-brand" : "text-faint",
            )}
          />
        )}
        <span className="truncate">{t.nav[id]}</span>
      </span>
      {count > 0 && (
        <span className="relative z-[1]">
          <Badge tone="brand">{count}</Badge>
        </span>
      )}
    </button>
  );
}

interface SidebarContentProps {
  activeTab: TabId;
  counts: NavCounts;
  onSelect: (id: TabId) => void;
  onOpenCommand: () => void;
  onOpenNewEntry: () => void;
  onPrefetch?: (id: TabId) => void;
  pillGroup: string;
}

function SidebarContent({
  activeTab,
  counts,
  onSelect,
  onOpenCommand,
  onOpenNewEntry,
  onPrefetch,
  pillGroup,
}: SidebarContentProps) {
  const { lang, setLang, resolvedTheme, setTheme, t } = useLanguage();
  const { currentUser, onSignOut } = useCurrentUser();
  const isSuperAdmin = !currentUser || currentUser.role === "super_admin";
  const utilityItems = UTILITY_ITEMS.filter((id) => isSuperAdmin || !ADMIN_ONLY_TABS.has(id));

  return (
    <div className="flex flex-col h-full py-4 px-3">
      <div className="flex items-center gap-2.5 px-2 pe-9 lg:pe-2 pb-3.5 border-b border-rule">
        <BrandMark className="w-6 h-6 text-ink shrink-0" />
        <div className="min-w-0">
          <div className="text-[15px] font-bold text-ink leading-tight truncate">{t.brand}</div>
          <div className="text-xs text-faint truncate">{t.subtitle}</div>
        </div>
      </div>

      <div className="py-3 space-y-2">
        <button
          type="button"
          onClick={onOpenNewEntry}
          className="w-full h-9 px-3 rounded-control bg-primary text-on-primary text-[13px] font-medium inline-flex items-center justify-center gap-2 hover:bg-primary-hover pressable cursor-pointer"
        >
          <IconPlus className="w-4 h-4 shrink-0" />
          <span className="truncate">{t.newEntryTrigger}</span>
        </button>

        <Tooltip>
          <TooltipTrigger
            render={
              <button
                type="button"
                onClick={onOpenCommand}
                className="w-full h-8 px-2.5 rounded-control border border-border bg-surface text-xs text-muted hover:text-ink hover:border-control flex items-center justify-between gap-2 pressable cursor-pointer"
              >
                <span className="inline-flex items-center gap-2 truncate">
                  <IconSearch className="w-3.5 h-3.5 text-faint shrink-0" />
                  <span className="truncate">{t.nav.more}...</span>
                </span>
                <kbd className="text-xs num text-faint hidden sm:inline">⌘K</kbd>
              </button>
            }
          />
          <TooltipContent side="right">{t.commandPlaceholder}</TooltipContent>
        </Tooltip>
      </div>

      <nav className="flex-1 overflow-y-auto space-y-5 pe-0.5 scroll-contain" aria-label={t.brand}>
        {MAIN_NAV_GROUPS.map((group) => (
          <div key={group.key}>
            <div className="px-2.5 pb-1.5 text-xs font-medium text-faint">{t[group.titleKey]}</div>
            <div className="space-y-0.5">
              {group.items.map((id) => (
                <NavItemButton
                  key={id}
                  id={id}
                  active={activeTab === id}
                  count={counts[id] || 0}
                  onClick={onSelect}
                  onPrefetch={onPrefetch}
                  pillGroup={pillGroup}
                />
              ))}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-rule pt-3 mt-3 space-y-2.5">
        <div className="space-y-0.5">
          {utilityItems.map((id) => (
            <NavItemButton
              key={id}
              id={id}
              compact
              active={activeTab === id}
              count={counts[id] || 0}
              onClick={onSelect}
              onPrefetch={onPrefetch}
              pillGroup={pillGroup}
            />
          ))}
        </div>

        <div className="pt-2 border-t border-rule space-y-2 px-1">
          {currentUser && (
            <div className="flex items-center justify-between gap-2 text-xs text-muted px-1">
              <span className="truncate font-medium text-ink">
                {currentUser.handle
                  ? `@${currentUser.handle}`
                  : currentUser.display_name || currentUser.email}
              </span>
              {onSignOut && (
                <Tooltip>
                  <TooltipTrigger
                    render={
                      <button
                        type="button"
                        onClick={() => void onSignOut()}
                        className="text-faint hover:text-ink inline-flex items-center gap-1 shrink-0 pressable cursor-pointer"
                      >
                        <IconLogOut className="w-3.5 h-3.5" />
                        <span>{t.authUi.signOut}</span>
                      </button>
                    }
                  />
                  <TooltipContent>{t.authUi.signOut}</TooltipContent>
                </Tooltip>
              )}
            </div>
          )}
          <div className="flex items-center justify-between gap-2">
            <Tooltip>
              <TooltipTrigger
                render={
                  <button
                    type="button"
                    onClick={() => void setLang(lang === "ar" ? "en" : "ar")}
                    className="h-8 px-2.5 rounded-control border border-border bg-surface text-xs font-medium text-muted hover:text-ink pressable cursor-pointer"
                  >
                    {lang === "ar" ? "English" : "العربية"}
                  </button>
                }
              />
              <TooltipContent>{t.commandToggleLang}</TooltipContent>
            </Tooltip>

            <Tooltip>
              <TooltipTrigger
                render={
                  <button
                    type="button"
                    onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
                    aria-label={t.themeLabel}
                    className="h-8 w-8 rounded-control border border-border bg-surface inline-flex items-center justify-center text-muted hover:text-ink pressable cursor-pointer"
                  >
                    {resolvedTheme === "dark" ? (
                      <IconSun className="w-4 h-4" />
                    ) : (
                      <IconMoon className="w-4 h-4" />
                    )}
                  </button>
                }
              />
              <TooltipContent>{t.themeLabel}</TooltipContent>
            </Tooltip>
          </div>
        </div>
      </div>
    </div>
  );
}

interface DockTabProps {
  id: TabId;
  active: boolean;
  badge: number;
  onNavigate: (id: TabId) => void;
  onPrefetch?: (id: TabId) => void;
}

function DockTab({ id, active, badge, onNavigate, onPrefetch }: DockTabProps) {
  const { t } = useLanguage();
  const Icon = NAV_ICONS[id];
  const triggerPrefetch = () => onPrefetch?.(id);
  return (
    <button
      type="button"
      onClick={() => onNavigate(id)}
      onMouseEnter={triggerPrefetch}
      onFocus={triggerPrefetch}
      aria-current={active ? "page" : undefined}
      className={cn(
        "flex flex-col items-center justify-center gap-0.5 min-h-[44px] h-full relative pressable cursor-pointer",
        active ? "text-ink font-semibold" : "text-muted",
      )}
    >
      {active && (
        <SlidingPill
          layoutId="dock-active-indicator"
          className="top-0 inset-x-4 h-0.5 rounded-full bg-brand"
        />
      )}
      <span className="relative">
        {Icon && <Icon className={cn("w-4 h-4", active && "text-brand")} />}
        {badge > 0 && <span className="absolute -top-1 -end-2 w-2 h-2 rounded-full bg-brand" />}
      </span>
      <span className="text-xs truncate max-w-[72px]">{t.nav[id]}</span>
    </button>
  );
}

export interface AppShellProps {
  activeTab: TabId;
  counts?: NavCounts;
  onNavigate: (id: TabId) => void;
  onOpenCommand: () => void;
  onOpenNewEntry: () => void;
  onPrefetch?: (id: TabId) => void;
  children: ReactNode;
}

export function AppShell({
  activeTab,
  counts = {},
  onNavigate,
  onOpenCommand,
  onOpenNewEntry,
  onPrefetch,
  children,
}: AppShellProps) {
  const { t } = useLanguage();
  const [drawerOpen, setDrawerOpen] = useState(false);

  // biome-ignore lint/correctness/useExhaustiveDependencies: close mobile drawer when activeTab changes
  useEffect(() => {
    setDrawerOpen(false);
  }, [activeTab]);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  return (
    <div className="min-h-dvh bg-ground text-ink flex flex-col lg:flex-row">
      {/* Desktop Sticky Sidebar */}
      <aside className="hidden lg:block w-[248px] shrink-0 border-e border-border sticky top-0 h-dvh bg-ground">
        <SidebarContent
          activeTab={activeTab}
          counts={counts}
          onSelect={onNavigate}
          onOpenCommand={onOpenCommand}
          onOpenNewEntry={onOpenNewEntry}
          onPrefetch={onPrefetch}
          pillGroup="desktop"
        />
      </aside>

      {/* Mobile & Tablet Safe-Area Header */}
      <header className="lg:hidden sticky top-0 z-30 pt-safe bg-ground/95 backdrop-blur-sm border-b border-border">
        <div className="h-[52px] px-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label={t.nav.more}
              className="w-11 h-11 -ms-1.5 rounded-control inline-flex items-center justify-center text-ink hover:bg-raised pressable shrink-0"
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

          <button
            type="button"
            onClick={onOpenCommand}
            aria-label={t.search || t.nav.more}
            className="w-11 h-11 -me-1.5 rounded-control inline-flex items-center justify-center text-muted hover:text-ink hover:bg-raised pressable shrink-0"
          >
            <IconSearch className="w-5 h-5" />
          </button>
        </div>
      </header>

      {/* Mobile & Tablet Full Navigation Drawer */}
      {drawerOpen && (
        <div
          className="fixed inset-0 z-50 lg:hidden bg-black/55 backdrop-blur-[2px] flex"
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
              onOpenNewEntry={() => {
                setDrawerOpen(false);
                onOpenNewEntry();
              }}
              onPrefetch={onPrefetch}
              pillGroup="drawer"
            />
          </div>
        </div>
      )}

      {/* Fluid Workspace Canvas */}
      <main className="flex-1 min-w-0 pb-24 md:pb-10">
        <div className="max-w-[1220px] mx-auto px-4 sm:px-6 lg:px-8 py-5 sm:py-7">{children}</div>
      </main>

      {/* Phone Bottom Dock (5 slots, thumb zone) */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-surface/95 backdrop-blur-md border-t border-border pb-safe px-2"
        aria-label={t.navCore}
      >
        <div className="grid grid-cols-5 h-14 items-center">
          <DockTab
            id="home"
            active={activeTab === "home"}
            badge={counts.home || 0}
            onNavigate={onNavigate}
            onPrefetch={onPrefetch}
          />
          <DockTab
            id="entries"
            active={activeTab === "entries"}
            badge={counts.entries || 0}
            onNavigate={onNavigate}
            onPrefetch={onPrefetch}
          />
          <div className="flex items-center justify-center min-h-[44px] h-full">
            <button
              type="button"
              onClick={onOpenNewEntry}
              aria-label={t.addEntry}
              className="w-12 h-11 rounded-full bg-primary text-on-primary shadow-md flex items-center justify-center pressable cursor-pointer"
            >
              <IconPlus className="w-5 h-5" />
            </button>
          </div>
          <DockTab
            id="planner"
            active={activeTab === "planner"}
            badge={counts.planner || 0}
            onNavigate={onNavigate}
            onPrefetch={onPrefetch}
          />
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            className="flex flex-col items-center justify-center gap-0.5 min-h-[44px] h-full text-muted pressable cursor-pointer"
          >
            <span className="relative">
              <IconMenu className="w-4 h-4" />
              {(counts.inbox || 0) > 0 && (
                <span className="absolute -top-1 -end-1.5 w-2 h-2 rounded-full bg-brand" />
              )}
            </span>
            <span className="text-xs">{t.nav.more}</span>
          </button>
        </div>
      </nav>
    </div>
  );
}
