import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  BarChart3,
  Camera,
  Check,
  ChevronLeft,
  Download,
  Home,
  Inbox,
  List,
  LogOut,
  Menu,
  MessageSquare,
  Mic,
  Moon,
  Plus,
  RotateCcw,
  Search,
  Send,
  Settings,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Sun,
  Target,
  Trash2,
  TrendingUp,
  Upload,
  Users,
  X,
} from "lucide-react";
import type { ReactElement } from "react";

interface IconProps {
  className?: string;
}

const STROKE = 1.75;

/** Bespoke bilingual F / ف Falousi monogram — kept untouched from Concept A. */
export function BrandMark({ className = "w-5 h-5" }: IconProps) {
  return (
    <svg viewBox="0 0 32 32" className={className} fill="none" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#0b0d0c" stroke="#252a27" strokeWidth="1" />
      <g transform="scale(0.0625)">
        <path d="M153 180h114c-10 8-18 17-24 27h-64v166h-26V180z" fill="#3fd0bc" />
        <path d="M179 286h78a57 57 0 1 1 52 27H179v-27z" fill="#3fd0bc" />
        <path
          d="M284 256c0-15 11-26 25-26 14 0 25 11 25 26 0 7-2 13-6 17h-38c-4-4-6-10-6-17z"
          fill="#0b0d0c"
        />
        <circle cx="309" cy="158" r="20" fill="#3fd0bc" />
        <polygon points="179,313 218,313 248,286 209,286" fill="#0a6b60" />
      </g>
    </svg>
  );
}

export const IconChat = ({ className = "w-4 h-4" }: IconProps) => (
  <MessageSquare className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconHome = ({ className = "w-4 h-4" }: IconProps) => (
  <Home className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconEntries = ({ className = "w-4 h-4" }: IconProps) => (
  <List className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconImport = ({ className = "w-4 h-4" }: IconProps) => (
  <Upload className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconCharts = ({ className = "w-4 h-4" }: IconProps) => (
  <BarChart3 className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconPlanner = ({ className = "w-4 h-4" }: IconProps) => (
  <Target className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconInvestments = ({ className = "w-4 h-4" }: IconProps) => (
  <TrendingUp className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconPeople = ({ className = "w-4 h-4" }: IconProps) => (
  <Users className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconInbox = ({ className = "w-4 h-4" }: IconProps) => (
  <Inbox className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconTraces = ({ className = "w-4 h-4" }: IconProps) => (
  <Sparkles className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconSettings = ({ className = "w-4 h-4" }: IconProps) => (
  <Settings className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconPlus = ({ className = "w-4 h-4" }: IconProps) => (
  <Plus className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconMic = ({ className = "w-4 h-4" }: IconProps) => (
  <Mic className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconCamera = ({ className = "w-4 h-4" }: IconProps) => (
  <Camera className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconSearch = ({ className = "w-4 h-4" }: IconProps) => (
  <Search className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconMenu = ({ className = "w-5 h-5" }: IconProps) => (
  <Menu className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconClose = ({ className = "w-4 h-4" }: IconProps) => (
  <X className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconSend = ({ className = "w-4 h-4" }: IconProps) => (
  <Send className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconSun = ({ className = "w-4 h-4" }: IconProps) => (
  <Sun className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconMoon = ({ className = "w-4 h-4" }: IconProps) => (
  <Moon className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconDownload = ({ className = "w-4 h-4" }: IconProps) => (
  <Download className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconChevron = ({ className = "w-3.5 h-3.5" }: IconProps) => (
  <ChevronLeft className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconCheck = ({ className = "w-4 h-4" }: IconProps) => (
  <Check className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconTrash = ({ className = "w-4 h-4" }: IconProps) => (
  <Trash2 className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconSliders = ({ className = "w-4 h-4" }: IconProps) => (
  <SlidersHorizontal className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconArrowUp = ({ className = "w-3.5 h-3.5" }: IconProps) => (
  <ArrowUp className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconArrowDown = ({ className = "w-3.5 h-3.5" }: IconProps) => (
  <ArrowDown className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconRotateCcw = ({ className = "w-4 h-4" }: IconProps) => (
  <RotateCcw className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconAlertTriangle = ({ className = "w-4 h-4" }: IconProps) => (
  <AlertTriangle className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconShield = ({ className = "w-4 h-4" }: IconProps) => (
  <Shield className={className} strokeWidth={STROKE} aria-hidden="true" />
);
export const IconLogOut = ({ className = "w-4 h-4" }: IconProps) => (
  <LogOut className={className} strokeWidth={STROKE} aria-hidden="true" />
);

export const NAV_ICONS: Record<string, (props: IconProps) => ReactElement> = {
  home: IconHome,
  entries: IconEntries,
  categories: IconSliders,
  charts: IconCharts,
  planner: IconPlanner,
  investments: IconInvestments,
  people: IconPeople,
  chat: IconChat,
  inbox: IconInbox,
  import: IconImport,
  traces: IconTraces,
  admin: IconShield,
  settings: IconSettings,
};
