export type Language = "ar" | "en";
export type ThemeMode = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export type TabId =
  | "home"
  | "entries"
  | "categories"
  | "charts"
  | "planner"
  | "investments"
  | "people"
  | "chat"
  | "inbox"
  | "import"
  | "traces"
  | "admin"
  | "settings";

export type EntryKind =
  | "free"
  | "fixed"
  | "goal"
  | "income"
  | "saving"
  | "transfer"
  | "to_person"
  | "from_person"
  | "refund"
  | string;

export interface Account {
  id: string;
  name: string;
  type?: string;
  balance_pt?: number;
  liquid?: boolean;
  has_valuation?: boolean;
  value_pt?: number | null;
  at_cost?: boolean;
  as_of?: string;
  default?: boolean;
  active?: boolean;
  [key: string]: unknown;
}

export interface CategoryNode {
  id: string;
  name?: string;
  name_en?: string;
  name_ar?: string;
  parent?: string;
  parent_id?: string;
  children?: CategoryNode[];
  total_pt?: number;
  count?: number;
  share_pct?: number;
  parent_share_pct?: number;
  isOther?: boolean;
  isDirectSelf?: boolean;
  [key: string]: unknown;
}

export interface Merchant {
  id: string;
  name?: string;
  name_en?: string;
  name_ar?: string;
  aliases?: string[];
  category?: string;
  category_id?: string;
  mode?: string;
  count?: number;
  total_pt?: number;
  merged_into?: string;
  [key: string]: unknown;
}

export interface ShareItem {
  person: string;
  pt: number;
  amount?: number | string;
  paid?: boolean;
  [key: string]: unknown;
}

export interface ReceiptLine {
  id?: string;
  name?: string;
  qty?: number | string;
  unit?: string;
  unit_pt?: number;
  total_pt?: number;
  price?: number | string;
  category?: string;
  category_id?: string;
  category_source?: string;
  [key: string]: unknown;
}

export interface ReceiptData {
  merchant?: string;
  merchant_id?: string;
  lines?: ReceiptLine[];
  vat_pt?: number;
  service_pt?: number;
  total_pt?: number;
  mismatch_pt?: number;
  [key: string]: unknown;
}

export interface Entry {
  id: string;
  date?: string;
  time?: string;
  logged?: string;
  kind?: EntryKind;
  amount_pt?: number;
  my_share_pt?: number;
  note?: string;
  raw_note?: string;
  merchant?: string;
  merchant_id?: string;
  merchant_key?: string;
  merchant_name_en?: string;
  merchant_name_ar?: string;
  category?: string;
  category_id?: string;
  category_source?: string;
  account?: string;
  to_account?: string;
  person?: string;
  paid_by?: string;
  shares?: ShareItem[];
  receipt?: ReceiptData;
  source?: string;
  group_id?: string;
  trace_id?: string;
  refund_of?: string;
  memory_attribution?: string;
  memory_rule_id?: string;
  memory_suggestion?: Record<string, unknown> | null;
  category_splits?: Array<Record<string, unknown>>;
  [key: string]: unknown;
}

export interface Goal {
  id: string;
  name: string;
  price_pt: number;
  saved_pt?: number;
  priority?: number;
  status?: string;
  [key: string]: unknown;
}

export interface PersonItem {
  key: string;
  name: string;
  balance_pt?: number;
  net_pt?: number;
  friend_user_id?: string;
  friend_handle?: string;
  [key: string]: unknown;
}

export interface Friend {
  id?: string;
  user_id?: string;
  handle?: string;
  display_name?: string;
  name?: string;
  status?: string;
  [key: string]: unknown;
}

export interface Proposal {
  id: string;
  type: string;
  title?: string;
  summary?: string;
  status?: string;
  payload?: Record<string, unknown>;
  created_utc?: string;
  [key: string]: unknown;
}

export interface UserProfile {
  id?: string;
  user_id?: string;
  email?: string;
  handle?: string;
  display_name?: string;
  role?: "super_admin" | "member" | string;
  status?: string;
  telegram_linked?: boolean;
  sms_key_configured?: boolean;
  sms_key_hint?: string;
  [key: string]: unknown;
}

export interface RefData {
  accounts: Account[];
  categories: CategoryNode[];
  merchants: Merchant[];
  goals: Goal[];
  people: PersonItem[];
  friends: Friend[];
}

export interface SelectOption {
  value: string;
  label: string;
  secondary?: string;
  keywords?: string[];
  badge?: string;
  disabled?: boolean;
  [key: string]: unknown;
}

export interface TabItem<T extends string = string> {
  value: T;
  label: string;
  badge?: number | string;
}

// biome-ignore lint/suspicious/noExplicitAny: dynamic bilingual i18n dictionary
export type Dict = Record<string, any>;
