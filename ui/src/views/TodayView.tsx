import { useCallback, useEffect, useState } from "react";
import { api2, type Today } from "../api";
import { BountyItem } from "../components/BountyItem";
import { CheckBox, useCheckBox } from "../components/CheckBox";
import { ProfileEditor } from "../components/ProfileEditor";
import { usd } from "../format";

type Go = (tab: "bounties" | "airdrops" | "approvals" | "setup") => void;

export function TodayView({ go, onCheck }: { go: Go; onCheck: (target: string) => void }) {
  const { value, setValue } = useCheckBox();
  const [data, setData] = useState<Today | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api2
      .today()
      .then(setData)
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  return (
    <section aria-labelledby="today-title">
      <h1 id="today-title">Not sure about a link? Check it first.</h1>
      <p className="lede">Paste a link, an address, or what your wallet is asking you to sign.</p>
      <CheckBox value={value} onChange={setValue} onCheck={() => value.trim() && onCheck(value)} />

      <h2 className="week-title">This week</h2>
      {!data && !error && (
        <p className="empty" role="status">
          Asking the bounty boards and airdrop sources…
        </p>
      )}

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      {data && !data.profile_complete && (
        <div className="setup-prompt">
          <h3>Pick your skills</h3>
          <p>Kestrel uses them to find paid work you can actually win.</p>
          <ProfileEditor compact onSaved={load} />
        </div>
      )}

      {data && (
        <div className="today">
          <section className="today-block">
            <div className="block-head">
              <h3>Paid work that fits you</h3>
              <button className="link-button" onClick={() => go("bounties")}>
                See all bounties
              </button>
            </div>
            {data.bounties.length > 0 ? (
              <ul className="bounties">
                {data.bounties.map((b) => (
                  <BountyItem key={b.id} item={b} compact />
                ))}
              </ul>
            ) : (
              <p className="empty">
                {data.bounty_sources.some((s) => s.ran)
                  ? "Nothing matching your skills is open right now."
                  : "The bounty sources didn't answer. Try again in a few minutes."}
              </p>
            )}
          </section>

          <section className="today-block">
            <div className="block-head">
              <h3>Protocols worth researching</h3>
              <button className="link-button" onClick={() => go("airdrops")}>
                Open airdrop research
              </button>
            </div>
            {data.protocols.length > 0 ? (
              <ul className="plain-list">
                {data.protocols.map((p) => (
                  <li key={p.slug}>
                    <strong>{p.name}</strong> <span className="sub-inline">{p.category}, {usd(p.tvl)} locked</span>
                    <span className="sub">{p.reasons.slice(1, 3).join(". ")}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="empty">{data.protocols_error ?? "Nothing new to suggest."}</p>
            )}
            {data.watchlist.length > 0 && (
              <p className="hint">
                Watching {data.watchlist.length}:{" "}
                {data.watchlist.map((w) => `${w.name}${w.last_used ? ` (last used ${w.last_used})` : ""}`).join(", ")}
              </p>
            )}
          </section>

          <section className="today-block">
            <div className="block-head">
              <h3>Wallet safety</h3>
              <button className="link-button" onClick={() => go(data.wallet ? "approvals" : "setup")}>
                {data.wallet ? "Review approvals" : "Add your wallet"}
              </button>
            </div>
            {!data.wallet && <p>Add your public wallet address to see which apps can still move your tokens.</p>}
            {data.approvals && data.approvals.danger > 0 && (
              <p className="warn">
                {data.approvals.danger} approval{data.approvals.danger === 1 ? " goes" : "s go"} to contracts flagged as
                malicious. Revoke {data.approvals.danger === 1 ? "it" : "them"} now.
              </p>
            )}
            {data.approvals && data.approvals.danger === 0 && (
              <p>
                {data.approvals.total} active approval{data.approvals.total === 1 ? "" : "s"},{" "}
                {data.approvals.risky > 0 ? `${data.approvals.risky} worth reviewing.` : "none look risky."}
              </p>
            )}
            {data.approvals_error && <p className="hint">Couldn't check approvals: {data.approvals_error}</p>}
          </section>
        </div>
      )}
    </section>
  );
}
