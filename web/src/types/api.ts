import type {
  Account,
  CategoryNode,
  Entry,
  Friend,
  Goal,
  Merchant,
  PersonItem,
  Proposal,
  UserProfile,
} from "./domain";

export interface JsonObject {
  [key: string]: unknown;
}

export interface ApiRequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  force?: boolean;
  raw?: boolean;
  noCache?: boolean;
}

export interface HomeData {
  mode?: "monthly" | "income" | string;
  month?: string;
  pool_start?: string;
  pool_state?: "empty" | "active" | string;
  budget_pt?: number;
  used_pt?: number;
  remaining_pt?: number;
  daily_safe_pt?: number;
  days_left?: number;
  liquid_pt?: number;
  investments_pt?: number | null;
  net_worth_pt?: number;
  accounts?: Account[];
  categories?: CategoryNode[];
  merchants?: Merchant[];
  goals?: Goal[];
  people?: PersonItem[];
  friends?: Friend[];
  recent?: Entry[];
  inbox_count?: number;
  on_track?: {
    over_budget?: boolean;
    over_projected?: boolean;
    days?: Array<{ day: number; date?: string; actual?: number | null; pace?: number | null }>;
    future?: Array<{ day: number; date?: string; pace?: number | null }>;
    pace_sentence_en?: string;
    pace_sentence_ar?: string;
    [key: string]: unknown;
  };
  formula?: JsonObject;
  insight?: JsonObject;
  [key: string]: unknown;
}

export interface EntriesResponse {
  entries: Entry[];
  days?: Array<{ date: string; free_pt: number; count: number }>;
  months?: string[];
  month?: string;
  accounts?: Account[];
  categories?: CategoryNode[];
  merchants?: Merchant[];
  people?: PersonItem[];
  total_count?: number;
  [key: string]: unknown;
}

export interface DashboardData {
  range?: string;
  basis?: string;
  budget_pt?: number;
  categories?: CategoryNode[];
  category_analytics?: JsonObject;
  top_items?: Array<JsonObject>;
  top_merchants?: Array<JsonObject>;
  accounts?: Account[];
  people?: PersonItem[];
  [key: string]: unknown;
}

export interface InboxData {
  proposals?: Proposal[];
  followups?: Array<JsonObject>;
  [key: string]: unknown;
}

export interface AuthMeResponse {
  user?: UserProfile;
  needs_onboarding?: boolean;
  [key: string]: unknown;
}
