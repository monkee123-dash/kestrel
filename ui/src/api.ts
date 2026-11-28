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
  keys: { goplus: boolean; etherscan: boolean };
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
