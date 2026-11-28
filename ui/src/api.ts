export type Severity = "info" | "caution" | "danger";
export type Verdict = "safe" | "caution" | "danger" | "unknown";
export type Kind = "url" | "address" | "source";

export interface Finding {
  code: string;
  severity: Severity;
  title: string;
  detail: string;
  source: string;
}

export interface CheckStatus {
  name: string;
  ran: boolean;
  note: string;
}

export interface Report {
  id?: number;
  target: string;
  kind: Kind;
  chain_id: string | null;
  findings: Finding[];
  checks: CheckStatus[];
  facts: Record<string, string>;
  verdict: Verdict;
  summary: string;
}

export interface Approval {
  token: string;
  token_symbol: string;
  token_address: string;
  spender: string;
  spender_name: string;
  amount: string;
  unlimited: boolean;
  risk: Severity;
  reasons: string[];
}

export interface ApprovalsResponse {
  owner: string;
  chain_id: string;
  revoke_url: string;
  approvals: Approval[];
}

export interface Health {
  version: string;
  keys: { goplus: boolean; etherscan: boolean; github: boolean; superteam: boolean };
  chains: Record<string, string>;
  default_chain: string;
}

export interface HistoryRow {
  id: number;
  created_at: string;
  target: string;
  kind: Kind;
  chain_id: string | null;
  verdict: Verdict;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new Error("Kestrel's engine isn't running. Start it with: kestrel serve");
  }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg = body.error ?? body.detail ?? `Request failed (${res.status})`;
    throw new Error(typeof msg === "string" ? msg : "That input couldn't be checked.");
  }
  return body as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  check: (target: string, chain_id: string) =>
    request<Report>("/api/check", { method: "POST", body: JSON.stringify({ target, chain_id }) }),
  approvals: (chain: string, owner: string) =>
    request<ApprovalsResponse>(`/api/approvals/${encodeURIComponent(chain)}/${encodeURIComponent(owner)}`),
  history: () => request<HistoryRow[]>("/api/history?limit=100"),
  historyItem: (id: number) => request<Report>(`/api/history/${id}`),
  clearHistory: () => request<{ ok: boolean }>("/api/history", { method: "DELETE" }),
};

export interface Listing {
  id: string;
  source: string;
  title: string;
  url: string;
  sponsor: string;
  sponsor_verified: boolean;
  kind: string;
  reward_usd: number | null;
  reward_text: string;
  deadline: string | null;
  submissions: number | null;
  skills: string[];
  agent_allowed: boolean;
  comments: number | null;
  trust_warning: string;
  score: number;
  reasons: string[];
  per_competitor_usd: number | null;
  days_left: number | null;
  matched_skills: string[];
}

export interface Venue {
  name: string;
  url: string;
  what: string;
  pays: string;
  good_for: string[];
  note: string;
}

export interface RadarResult {
  listings: Listing[];
  sources: CheckStatus[];
  venues: Venue[];
  fetched_at: number;
}

export interface Protocol {
  slug: string;
  name: string;
  category: string;
  chains: string[];
  tvl: number;
  change_7d: number | null;
  listed_at: string | null;
  url: string;
  twitter: string | null;
  score: number;
  reasons: string[];
  watched?: boolean;
}

export interface Lesson {
  title: string;
  detail: string;
}

export interface AirdropsResult {
  protocols: Protocol[];
  source: CheckStatus;
  lessons: Lesson[];
}

export interface WatchRow {
  slug: string;
  name: string;
  url: string;
  added_at: string;
  notes: string;
  last_used: string | null;
}

export interface Profile {
  wallet: string;
  skills: string[];
  default_chain: string;
}

export interface Today {
  profile_complete: boolean;
  wallet: string;
  bounties: Listing[];
  bounty_sources: CheckStatus[];
  protocols: Protocol[];
  protocols_error?: string;
  watchlist: WatchRow[];
  approvals: { total: number; risky: number; danger: number; chain_id: string } | null;
  approvals_error?: string;
}

export const api2 = {
  profile: () => request<Profile>("/api/profile"),
  saveProfile: (p: Profile) => request<Profile>("/api/profile", { method: "PUT", body: JSON.stringify(p) }),
  skills: () => request<Record<string, string>>("/api/skills"),
  bounties: (refresh = false) => request<RadarResult>(`/api/bounties${refresh ? "?refresh=true" : ""}`),
  checklist: (kind: string) => request<string[]>(`/api/bounties/checklist/${encodeURIComponent(kind)}`),
  airdrops: (refresh = false) => request<AirdropsResult>(`/api/airdrops${refresh ? "?refresh=true" : ""}`),
  watchlist: () => request<WatchRow[]>("/api/watchlist"),
  watch: (slug: string, name: string, url: string) =>
    request<{ ok: boolean }>("/api/watchlist", { method: "POST", body: JSON.stringify({ slug, name, url }) }),
  updateWatch: (slug: string, body: { notes?: string; last_used?: string }) =>
    request<{ ok: boolean }>(`/api/watchlist/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  unwatch: (slug: string) => request<{ ok: boolean }>(`/api/watchlist/${encodeURIComponent(slug)}`, { method: "DELETE" }),
  today: () => request<Today>("/api/today"),
};
