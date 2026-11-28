import { useEffect, useState } from "react";
import { api, type ApprovalsResponse, type Health } from "../api";
import { ChainSelect } from "../components/ChainSelect";

const RISK_LABEL = { danger: "Revoke now", caution: "Review", info: "Looks fine" } as const;

export function ApprovalsView({ health }: { health: Health | null }) {
  const [owner, setOwner] = useState("");
  const [chain, setChain] = useState("1");
  const [data, setData] = useState<ApprovalsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (health) setChain(health.default_chain);
  }, [health]);

  const valid = /^0x[0-9a-fA-F]{40}$/.test(owner.trim());

  async function load() {
    setBusy(true);
    setError(null);
    try {
      setData(await api.approvals(chain, owner.trim()));
    } catch (e) {
      setError((e as Error).message);
      setData(null);
    } finally {
      setBusy(false);
    }
  }

  const risky = data?.approvals.filter((a) => a.risk !== "info").length ?? 0;

  return (
    <section aria-labelledby="approvals-title">
      <h1 id="approvals-title">Wallet approvals</h1>
      <p className="lede">
        Every time you approve a token, an app can keep moving it until you revoke that permission. Old or
        unlimited approvals are how most drained wallets lose funds after the fact.
      </p>

      <form
        className="intake intake-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) void load();
        }}
      >
        <label htmlFor="owner" className="visually-hidden">
          Wallet address
        </label>
        <input
          id="owner"
          value={owner}
          onChange={(e) => setOwner(e.target.value)}
          placeholder="Your public wallet address, 0x…"
          spellCheck={false}
          autoComplete="off"
          className="mono"
        />
        <ChainSelect id="approvals-chain" value={chain} onChange={setChain} chains={health?.chains} />
        <button className="primary" type="submit" disabled={!valid || busy}>
          {busy ? "Loading…" : "List approvals"}
        </button>
      </form>
      <p className="hint">Public address only. Kestrel reads public blockchain data and can't move anything.</p>

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      {data && data.approvals.length === 0 && (
        <p className="empty">No active token approvals on this chain. Nothing to revoke.</p>
      )}

      {data && data.approvals.length > 0 && (
        <>
          <p className="approvals-summary">
            {data.approvals.length} active approval{data.approvals.length === 1 ? "" : "s"}
            {risky > 0 ? `, ${risky} worth reviewing.` : ". None look risky."}{" "}
            <a href={data.revoke_url} target="_blank" rel="noreferrer noopener">
              Revoke on Revoke.cash
            </a>
          </p>
          <div className="table-wrap">
            <table className="approvals">
              <thead>
                <tr>
                  <th scope="col">Token</th>
                  <th scope="col">Approved to</th>
                  <th scope="col" className="num">
                    Amount
                  </th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {data.approvals.map((a) => (
                  <tr key={`${a.token_address}-${a.spender}`} className={`sev-${a.risk}`}>
                    <td>
                      <strong>{a.token_symbol}</strong>
                      <span className="sub">{a.token}</span>
                    </td>
                    <td>
                      {a.spender_name}
                      <span className="sub mono">{a.spender}</span>
                    </td>
                    <td className="num">{a.amount}</td>
                    <td>
                      <span className={`pill sev-${a.risk}`}>{RISK_LABEL[a.risk]}</span>
                      {a.reasons.map((r) => (
                        <span key={r} className="sub">
                          {r}
                        </span>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
