export type Severity = "info" | "caution" | "danger";
export type Verdict = "safe" | "caution" | "danger" | "unknown";
export type Kind = "url" | "address" | "source" | "request";
export type KeyName = "goplus" | "etherscan" | "github" | "superteam";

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
  keys: Record<KeyName, boolean>;
  chains: Record<string, string>;
  default_chain: string;
  pro?: boolean;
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
    if (Array.isArray(msg) && msg[0]?.msg) {
      throw new Error(String(msg[0].msg).replace(/^Value error, /, ""));
    }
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
  saveKey: (name: KeyName, value: string) =>
    request<Record<KeyName, boolean>>(`/api/keys/${name}`, { method: "PUT", body: JSON.stringify({ value }) }),
  removeKey: (name: KeyName) => request<Record<KeyName, boolean>>(`/api/keys/${name}`, { method: "DELETE" }),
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

// ----- Paper Desk, Ledger, Pro ------------------------------------------------

export interface Disclosure {
  version: number;
  items: { title: string; detail: string }[];
  accepted: boolean;
}

export interface RiskLimits {
  risk_per_trade_pct: number;
  max_position_pct: number;
  max_total_exposure_pct: number;
  max_open_positions: number;
  daily_loss_stop_pct: number;
  max_drawdown_pct: number;
}

export interface PaperPosition {
  symbol: string;
  amount: number;
  avg_price: number;
  stop_price: number | null;
  cost: number;
  price: number;
  value: number;
  unrealised: number;
  price_is_live: boolean;
}

export interface PaperTrade {
  id: number;
  ts: number;
  symbol: string;
  side: "buy" | "sell";
  amount: number;
  price: number;
  fee: number;
  slippage_bps: number;
  liquidity: "maker" | "taker";
  reason: string;
  pnl: number | null;
  bot_id: number | null;
}

export interface PaperBot {
  id: number;
  strategy: string;
  strategy_title: string;
  symbol: string;
  timeframe: string;
  enabled: boolean;
  last_note: string;
  band_30d: [number, number] | null;
}

export interface GateCheck {
  label: string;
  done: boolean;
  detail: string;
}

export interface StrategyInfo {
  id: string;
  title: string;
  summary: string;
  free: boolean;
  available: boolean;
}

export interface PaperStatus {
  started: boolean;
  accepted: boolean;
  venues: Record<string, string>;
  candle_venues: string[];
  strategies: StrategyInfo[];
  timeframes: string[];
  venue?: string;
  venue_name?: string;
  quote?: string;
  started_at?: string;
  starting_cash?: number;
  cash?: number;
  equity?: number;
  return_pct?: number;
  realised_pnl?: number;
  fees_paid?: number;
  exposure?: number;
  positions?: PaperPosition[];
  halted?: string | null;
  limits?: RiskLimits;
  open_orders?: {
    id: number;
    symbol: string;
    side: string;
    amount: number;
    limit_price: number;
    stop_price: number | null;
    reason: string;
  }[];
  bots?: PaperBot[];
  trades?: PaperTrade[];
  equity_curve?: [number, number][];
  gate?: { locked: boolean; checks: GateCheck[] };
  pro?: boolean;
}

export interface OrderInput {
  symbol: string;
  side: "buy" | "sell";
  type: "market" | "limit";
  amount?: number;
  limit_price?: number;
  stop_price?: number;
  reason?: string;
}

export interface PlaceResult {
  decision: { approved: boolean; amount: number; reason: string; notes: string[] };
  trade: PaperTrade | null;
  resting_order_id: number | null;
  message: string;
}

export interface BacktestResult {
  strategy: string;
  strategy_title: string;
  symbol: string;
  venue: string;
  timeframe: string;
  start: number;
  end: number;
  candles: number;
  starting_cash: number;
  ending_equity: number;
  return_pct: number;
  buy_hold_pct: number;
  max_drawdown_pct: number;
  round_trips: number;
  win_rate_pct: number | null;
  fees_paid: number;
  avg_slippage_bps: number | null;
  time_in_market_pct: number;
  open_position: boolean;
  band_30d: [number, number] | null;
  rejections: Record<string, number>;
  equity_curve: [number, number][];
  note: string;
}

export interface LedgerEntryInput {
  kind: "income" | "airdrop" | "buy" | "sell" | "swap";
  date: string;
  asset: string;
  amount: number;
  aud_value: number;
  fee_aud?: number;
  category?: string;
  to_asset?: string;
  to_amount?: number | null;
  for_services?: boolean;
  wallet?: string;
  tx_hash?: string;
  reason?: string;
  counterparty?: string;
  link?: string;
  notes?: string;
}

export interface LedgerEntry extends Required<Omit<LedgerEntryInput, "to_amount">> {
  id: number;
  created_at: string;
  to_amount: number | null;
}

export interface LedgerYear {
  fy: number;
  label: string;
  income_total: number;
  disposals: number;
  warnings: string[];
}

export interface LedgerData {
  entries: LedgerEntry[];
  kinds: Record<string, string>;
  categories: Record<string, string>;
  years: LedgerYear[];
  business_trader: boolean;
  pro: boolean;
  notes: string[];
}

export interface YearReport {
  fy: number;
  label: string;
  income_total: number;
  income_by_category: Record<string, number>;
  gains_discountable: number;
  gains_other: number;
  losses: number;
  losses_brought_forward: number;
  net_capital_gain: number;
  losses_carried_forward: number;
  disposals: {
    entry_id: number;
    date: string;
    asset: string;
    amount: number;
    proceeds: number;
    cost_base: number;
    gain: number;
    parcels: { acquired: string; discount_eligible: boolean }[];
  }[];
  warnings: string[];
  notes: string[];
}

export interface ProStatus {
  pro: boolean;
  message: string;
  plan?: string;
  name?: string;
  expires?: string | null;
  buy_url: string;
  features: { title: string; detail: string; available: boolean }[];
}

const json = (body: unknown) => ({ body: JSON.stringify(body) });

export const api3 = {
  disclosure: () => request<Disclosure>("/api/paper/disclosure"),
  acceptDisclosure: () => request<{ ok: boolean }>("/api/paper/disclosure", { method: "POST" }),
  paper: () => request<PaperStatus>("/api/paper"),
  startPaper: (starting_cash: number, venue: string) =>
    request<{ ok: boolean }>("/api/paper/start", { method: "POST", ...json({ starting_cash, venue }) }),
  setLimits: (limits: RiskLimits) => request<{ ok: boolean }>("/api/paper/limits", { method: "PUT", ...json(limits) }),
  order: (o: OrderInput) => request<PlaceResult>("/api/paper/orders", { method: "POST", ...json(o) }),
  cancelOrder: (id: number) => request<{ ok: boolean }>(`/api/paper/orders/${id}`, { method: "DELETE" }),
  tick: () => request<{ notes: string[] }>("/api/paper/tick", { method: "POST" }),
  backtest: (b: { strategy: string; symbol: string; venue: string; timeframe: string; days: number }) =>
    request<BacktestResult>("/api/paper/backtest", { method: "POST", ...json(b) }),
  addBot: (b: { strategy: string; symbol: string; timeframe: string; band_30d?: [number, number] | null }) =>
    request<{ id: number }>("/api/paper/bots", { method: "POST", ...json(b) }),
  toggleBot: (id: number, enabled: boolean) =>
    request<{ ok: boolean }>(`/api/paper/bots/${id}`, { method: "PATCH", ...json({ enabled }) }),
  removeBot: (id: number) => request<{ ok: boolean }>(`/api/paper/bots/${id}`, { method: "DELETE" }),

  ledger: () => request<LedgerData>("/api/ledger"),
  addEntry: (e: LedgerEntryInput) => request<LedgerEntry>("/api/ledger", { method: "POST", ...json(e) }),
  updateEntry: (id: number, e: LedgerEntryInput) =>
    request<{ ok: boolean }>(`/api/ledger/${id}`, { method: "PUT", ...json(e) }),
  deleteEntry: (id: number) => request<{ ok: boolean }>(`/api/ledger/${id}`, { method: "DELETE" }),
  setBusiness: (business_trader: boolean) =>
    request<{ ok: boolean }>("/api/ledger-settings", { method: "PUT", ...json({ business_trader }) }),
  report: (fy: number) => request<YearReport>(`/api/ledger/report/${fy}`),
  price: (asset: string, day: string) =>
    request<{ price: number; source: string }>(
      `/api/ledger-price?asset=${encodeURIComponent(asset)}&day=${encodeURIComponent(day)}`,
    ),

  pro: () => request<ProStatus>("/api/pro"),
  activatePro: (key: string) => request<ProStatus>("/api/pro", { method: "POST", ...json({ key }) }),
  removePro: () => request<ProStatus>("/api/pro", { method: "DELETE" }),
};

export const quote = (symbol: string) =>
  request<{ symbol: string; bid: number | null; ask: number | null; mid: number | null; venue: string }>(
    `/api/paper/quote?symbol=${encodeURIComponent(symbol)}`,
  );
