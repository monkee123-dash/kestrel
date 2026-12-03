import { useCallback, useEffect, useState } from "react";
import { api2, type AirdropsResult, type Protocol, type WatchRow } from "../api";
import { SourceLine } from "../components/SourceLine";
import { pct, usd } from "../format";

function WatchItem({ row, onChange, onLog }: { row: WatchRow; onChange: () => void; onLog: (row: WatchRow) => void }) {
  const [notes, setNotes] = useState(row.notes);
  return (
    <li className="watch">
      <div className="watch-head">
        <strong>{row.name}</strong>
        {row.url && (
          <a href={row.url} target="_blank" rel="noreferrer noopener">
            Site
          </a>
        )}
        <label className="inline-field">
          <span>Last used</span>
          <input
            type="date"
            value={row.last_used ?? ""}
            onChange={(e) => void api2.updateWatch(row.slug, { last_used: e.target.value }).then(onChange)}
          />
        </label>
        <button className="link-button small" onClick={() => onLog(row)}>
          Received an airdrop? Log it
        </button>
        <button className="link-button small" onClick={() => void api2.unwatch(row.slug).then(onChange)}>
          Remove
        </button>
      </div>
      <label className="visually-hidden" htmlFor={`notes-${row.slug}`}>
        Notes for {row.name}
      </label>
      <textarea
        id={`notes-${row.slug}`}
        className="notes"
        rows={2}
        value={notes}
        placeholder="What you did, amounts, points earned…"
        onChange={(e) => setNotes(e.target.value)}
        onBlur={() => notes !== row.notes && void api2.updateWatch(row.slug, { notes })}
      />
    </li>
  );
}

function ProtocolRow({ p, onWatch, onCheck }: { p: Protocol; onWatch: () => void; onCheck: (url: string) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr>
        <td>
          <button className="row-link" aria-expanded={open} onClick={() => setOpen(!open)}>
            <strong className="proto-name">{p.name}</strong>
          </button>
          <span className="sub">
            {p.category}, {p.chains.length} chain{p.chains.length === 1 ? "" : "s"}
          </span>
        </td>
        <td className="num">{usd(p.tvl)}</td>
        <td className={`num ${p.change_7d !== null && p.change_7d < 0 ? "down" : ""}`}>{pct(p.change_7d)}</td>
        <td className="num">{p.score.toFixed(0)}</td>
        <td className="actions">
          {p.watched ? (
            <span className="pill v-safe">Watching</span>
          ) : (
            <button className="secondary small" onClick={onWatch}>
              Watch
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr className="detail-row">
          <td colSpan={5}>
            <ul className="reasons">
              {p.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            {p.url && (
              <p className="detail-actions">
                <button className="link-button small" onClick={() => onCheck(p.url)}>
                  Check this site first
                </button>
                <a href={p.url} target="_blank" rel="noreferrer noopener" className="small">
                  {new URL(p.url).hostname}
                </a>
              </p>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

export function AirdropsView({ onCheck, onLog }: { onCheck: (url: string) => void; onLog: (row: WatchRow) => void }) {
  const [data, setData] = useState<AirdropsResult | null>(null);
  const [watch, setWatch] = useState<WatchRow[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, w] = await Promise.all([api2.airdrops(), api2.watchlist()]);
      setData(d);
      setWatch(w);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-labelledby="airdrops-title">
      <h1 id="airdrops-title">Airdrop research</h1>
      <p className="lede">
        Protocols with no token yet, ranked on public signals: money locked, growth, category, age. Nobody can
        predict airdrops, so treat this as a research list. Use protocols you'd use anyway, with one wallet.
      </p>

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      {watch.length > 0 && (
        <>
          <h2 className="section-title">Your watchlist</h2>
          <ul className="watchlist">
            {watch.map((w) => (
              <WatchItem key={w.slug} row={w} onChange={() => void load()} onLog={onLog} />
            ))}
          </ul>
        </>
      )}

      {data && (
        <>
          <h2 className="section-title">Tokenless protocols</h2>
          <SourceLine sources={[data.source]} />
          {data.protocols.length > 0 && (
            <div className="table-wrap">
              <table className="protocols">
                <thead>
                  <tr>
                    <th scope="col">Protocol</th>
                    <th scope="col" className="num">
                      Locked
                    </th>
                    <th scope="col" className="num">
                      7 days
                    </th>
                    <th scope="col" className="num">
                      Score
                    </th>
                    <th scope="col">
                      <span className="visually-hidden">Watch</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.protocols.map((p) => (
                    <ProtocolRow
                      key={p.slug}
                      p={p}
                      onCheck={onCheck}
                      onWatch={() => void api2.watch(p.slug, p.name, p.url).then(load)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2 className="section-title">What past airdrops checked</h2>
          <dl className="lessons">
            {data.lessons.map((l) => (
              <div key={l.title}>
                <dt>{l.title}</dt>
                <dd>{l.detail}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </section>
  );
}
