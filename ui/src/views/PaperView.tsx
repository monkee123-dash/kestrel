import { useCallback, useEffect, useState } from "react";
import {
  api3,
  quote,
  type BacktestResult,
  type Disclosure,
  type OrderInput,
  type PaperStatus,
  type PlaceResult,
  type RiskLimits,
} from "../api";
import { EquityChart } from "../components/EquityChart";
import { amount, money, price, signed, when } from "../format";

const REFRESH_MS = 60_000;

function DisclosureCard({ onAccepted }: { onAccepted: () => void }) {
  const [d, setD] = useState<Disclosure | null>(null);
  useEffect(() => {
    void api3.disclosure().then(setD);
  }, []);
  if (!d) return null;
  return (
    <div className="notice">
      <h2>Before you start</h2>
      <dl className="lessons">
        {d.items.map((i) => (
          <div key={i.title}>
            <dt>{i.title}</dt>
            <dd>{i.detail}</dd>
          </div>
        ))}
      </dl>
      <div className="form-actions">
        <button className="primary" onClick={() => void api3.acceptDisclosure().then(onAccepted)}>
          I understand
        </button>
      </div>
    </div>
  );
}

function StartForm({ venues, onStarted, restart }: { venues: Record<string, string>; onStarted: () => void; restart?: boolean }) {
  const [cash, setCash] = useState(10_000);
  const [venue, setVenue] = useState("btcmarkets");
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="panel"
      onSubmit={(e) => {
        e.preventDefault();
        api3.startPaper(cash, venue).then(onStarted, (err: Error) => setError(err.message));
      }}
    >
      <h2>{restart ? "Start over" : "Open a paper account"}</h2>
      <p className="hint">
        Prices and order books come from the venue you choose. {restart && "This clears every paper trade, order and bot."}
      </p>
      <div className="form-grid">
        <label className="field">
          <span>Starting paper cash (AUD)</span>
          <input type="number" min={100} step={100} value={cash} onChange={(e) => setCash(Number(e.target.value))} />
        </label>
        <label className="field">
          <span>Prices from</span>
          <select value={venue} onChange={(e) => setVenue(e.target.value)}>
            {Object.entries(venues).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <p className="warn">{error}</p>}
      <div className="form-actions">
        <button className="primary" type="submit">
          {restart ? "Reset paper account" : "Open paper account"}
        </button>
      </div>
    </form>
  );
}

function Stats({ s }: { s: PaperStatus }) {
  const q = s.quote ?? "AUD";
  return (
    <dl className="stats">
      <div>
        <dt>Account value</dt>
        <dd>{money(s.equity, q)}</dd>
      </div>
      <div>
        <dt>Since start</dt>
        <dd className={(s.return_pct ?? 0) < 0 ? "down" : ""}>{signed(s.return_pct ?? 0)}</dd>
      </div>
      <div>
        <dt>Cash</dt>
        <dd>{money(s.cash, q)}</dd>
      </div>
      <div>
        <dt>Fees paid</dt>
        <dd>{money(s.fees_paid, q)}</dd>
      </div>
    </dl>
  );
}

function OrderTicket({ s, onDone }: { s: PaperStatus; onDone: () => void }) {
  const [o, setO] = useState<OrderInput>({ symbol: `BTC/${s.quote ?? "AUD"}`, side: "buy", type: "market" });
  const [q, setQ] = useState<{ bid: number | null; ask: number | null } | null>(null);
  const [result, setResult] = useState<PlaceResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const num = (v: string) => (v === "" ? undefined : Number(v));

  useEffect(() => {
    setQ(null);
    const t = setTimeout(() => {
      if (/^[A-Z0-9]+\/[A-Z0-9]+$/.test(o.symbol)) quote(o.symbol).then(setQ, () => setQ(null));
    }, 400);
    return () => clearTimeout(t);
  }, [o.symbol]);

  return (
    <form
      className="panel ticket"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        setResult(null);
        api3
          .order({ ...o, reason: "manual" })
          .then((r) => {
            setResult(r);
            onDone();
          }, (err: Error) => setError(err.message))
          .finally(() => setBusy(false));
      }}
    >
      <div className="ticket-head">
        <h2>Place a paper order</h2>
        {q && (
          <span className="sub-inline mono">
            Bid {q.bid ? price(q.bid) : "–"} · Ask {q.ask ? price(q.ask) : "–"}
          </span>
        )}
      </div>
      <div className="form-grid">
        <label className="field">
          <span>Pair</span>
          <input value={o.symbol} onChange={(e) => setO({ ...o, symbol: e.target.value.toUpperCase().trim() })} />
        </label>
        <fieldset className="segmented" aria-label="Side">
          {(["buy", "sell"] as const).map((side) => (
            <label key={side}>
              <input type="radio" name="side" checked={o.side === side} onChange={() => setO({ ...o, side })} />
              <span>{side === "buy" ? "Buy" : "Sell"}</span>
            </label>
          ))}
        </fieldset>
        <label className="field">
          <span>Order type</span>
          <select value={o.type} onChange={(e) => setO({ ...o, type: e.target.value as OrderInput["type"] })}>
            <option value="market">Market (fill now)</option>
            <option value="limit">Limit (wait for a price)</option>
          </select>
        </label>
        {o.type === "limit" && (
          <label className="field">
            <span>Limit price</span>
            <input type="number" step="any" min={0} onChange={(e) => setO({ ...o, limit_price: num(e.target.value) })} />
          </label>
        )}
        {o.side === "buy" && (
          <label className="field">
            <span>Stop price</span>
            <input type="number" step="any" min={0} required onChange={(e) => setO({ ...o, stop_price: num(e.target.value) })} />
            <span className="hint">Sold automatically if the price falls here. Required.</span>
          </label>
        )}
        <label className="field">
          <span>Amount ({o.symbol.split("/")[0] || "coin"})</span>
          <input
            type="number"
            step="any"
            min={0}
            placeholder={o.side === "buy" ? "Sized from your stop" : "Everything held"}
            onChange={(e) => setO({ ...o, amount: num(e.target.value) })}
          />
        </label>
      </div>
      <div className="form-actions">
        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Checking…" : o.side === "buy" ? "Review and buy" : "Review and sell"}
        </button>
        <span className="hint">The risk engine checks every order before it fills.</span>
      </div>
      {error && <p className="warn">{error}</p>}
      {result && (
        <div className={`decision ${result.decision.approved ? "ok" : "no"}`} role="status">
          <strong>{result.decision.approved ? (result.trade ? "Filled" : "Accepted") : "Refused by the risk engine"}</strong>
          {result.trade && (
            <p className="mono">
              {result.trade.side} {amount(result.trade.amount)} at {price(result.trade.price)}, fee {money(result.trade.fee, s.quote)},
              slippage {result.trade.slippage_bps.toFixed(1)} bps
            </p>
          )}
          {!result.decision.approved && <p>{result.decision.reason}</p>}
          {result.decision.notes.map((n) => (
            <p key={n} className="hint">
              {n}
            </p>
          ))}
          {result.decision.approved && result.message && result.message !== "Filled." && <p className="hint">{result.message}</p>}
        </div>
      )}
    </form>
  );
}

function Positions({ s, onChange }: { s: PaperStatus; onChange: () => void }) {
  const q = s.quote ?? "AUD";
  const rows = s.positions ?? [];
  const orders = s.open_orders ?? [];
  if (!rows.length && !orders.length) return <p className="empty">No open positions.</p>;
  return (
    <>
      {rows.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Pair</th>
                <th scope="col" className="num">Amount</th>
                <th scope="col" className="num">Bought at</th>
                <th scope="col" className="num">Now</th>
                <th scope="col" className="num">Stop</th>
                <th scope="col" className="num">Open profit</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.symbol}>
                  <td>
                    <strong>{p.symbol}</strong>
                    {!p.price_is_live && <span className="sub">Last known price</span>}
                  </td>
                  <td className="num mono">{amount(p.amount)}</td>
                  <td className="num mono">{price(p.avg_price)}</td>
                  <td className="num mono">{price(p.price)}</td>
                  <td className="num mono">{p.stop_price ? price(p.stop_price) : "–"}</td>
                  <td className={`num mono ${p.unrealised < 0 ? "down" : ""}`}>{money(p.unrealised, q)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {orders.length > 0 && (
        <ul className="plain-list resting">
          {orders.map((o) => (
            <li key={o.id}>
              <span className="mono">
                Limit {o.side} {amount(o.amount)} {o.symbol} at {price(o.limit_price)}
              </span>{" "}
              <button className="link-button small" onClick={() => void api3.cancelOrder(o.id).then(onChange)}>
                Cancel
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function Backtest({ s, onBot }: { s: PaperStatus; onBot: () => void }) {
  const defaultVenue = s.venue && s.candle_venues.includes(s.venue) ? s.venue : "btcmarkets";
  const [form, setForm] = useState({ strategy: "sma_cross", symbol: `BTC/${s.quote ?? "AUD"}`, venue: defaultVenue, timeframe: "1h", days: 90 });
  const [r, setR] = useState<BacktestResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [botMsg, setBotMsg] = useState<string | null>(null);
  const chosen = s.strategies.find((x) => x.id === form.strategy);

  return (
    <div className="panel">
      <h2>Test a strategy on past prices</h2>
      <p className="hint">{chosen?.summary}</p>
      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          setBusy(true);
          setError(null);
          setBotMsg(null);
          api3
            .backtest(form)
            .then(setR, (err: Error) => setError(err.message))
            .finally(() => setBusy(false));
        }}
      >
        <label className="field span2">
          <span>Strategy</span>
          <select value={form.strategy} onChange={(e) => setForm({ ...form, strategy: e.target.value })}>
            {s.strategies.map((x) => (
              <option key={x.id} value={x.id} disabled={!x.available}>
                {x.title}
                {x.free ? "" : " (Pro)"}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Pair</span>
          <input value={form.symbol} onChange={(e) => setForm({ ...form, symbol: e.target.value.toUpperCase().trim() })} />
        </label>
        <label className="field">
          <span>Prices from</span>
          <select value={form.venue} onChange={(e) => setForm({ ...form, venue: e.target.value })}>
            {s.candle_venues.map((v) => (
              <option key={v} value={v}>
                {s.venues[v]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Candles</span>
          <select value={form.timeframe} onChange={(e) => setForm({ ...form, timeframe: e.target.value })}>
            {s.timeframes.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Period</span>
          <select value={form.days} onChange={(e) => setForm({ ...form, days: Number(e.target.value) })}>
            {[30, 90, 180, 365].map((d) => (
              <option key={d} value={d}>
                Last {d} days
              </option>
            ))}
          </select>
        </label>
        <div className="form-actions">
          <button className="primary" type="submit" disabled={busy}>
            {busy ? "Running…" : "Run backtest"}
          </button>
        </div>
      </form>
      {error && <p className="warn">{error}</p>}
      {r && (
        <div className="backtest">
          <p className="fineprint">{r.note}</p>
          <dl className="stats">
            <div>
              <dt>Strategy return</dt>
              <dd className={r.return_pct < 0 ? "down" : ""}>{signed(r.return_pct)}</dd>
            </div>
            <div>
              <dt>Just holding</dt>
              <dd className={r.buy_hold_pct < 0 ? "down" : ""}>{signed(r.buy_hold_pct)}</dd>
            </div>
            <div>
              <dt>Worst drop</dt>
              <dd>{signed(-r.max_drawdown_pct)}</dd>
            </div>
            <div>
              <dt>Trades</dt>
              <dd>
                {r.round_trips}
                {r.win_rate_pct !== null && <span className="sub">{r.win_rate_pct.toFixed(0)}% profitable</span>}
              </dd>
            </div>
          </dl>
          <EquityChart points={r.equity_curve} baseline={r.starting_cash} quote={s.quote ?? "AUD"} label="Backtest account value" />
          <p className="hint">
            {r.candles} candles, {money(r.fees_paid, s.quote)} in fees, average slippage{" "}
            {r.avg_slippage_bps !== null ? `${r.avg_slippage_bps.toFixed(1)} bps` : "–"}, in the market{" "}
            {r.time_in_market_pct.toFixed(0)}% of the time.
            {r.band_30d && ` A typical 30 days ranged from ${signed(r.band_30d[0], 1)} to ${signed(r.band_30d[1], 1)}.`}
          </p>
          {Object.keys(r.rejections).length > 0 && (
            <ul className="reasons">
              {Object.entries(r.rejections).map(([k, v]) => (
                <li key={k}>
                  Refused {v}×: {k}
                </li>
              ))}
            </ul>
          )}
          <div className="form-actions">
            <button
              className="secondary"
              onClick={() =>
                api3
                  .addBot({ strategy: r.strategy, symbol: r.symbol, timeframe: r.timeframe, band_30d: r.band_30d })
                  .then(() => {
                    setBotMsg("Paper bot started. It acts when each candle closes.");
                    onBot();
                  }, (err: Error) => setBotMsg(err.message))
              }
            >
              Run this as a paper bot
            </button>
            {botMsg && <span className="hint">{botMsg}</span>}
          </div>
        </div>
      )}
    </div>
  );
}

function Bots({ s, onChange }: { s: PaperStatus; onChange: () => void }) {
  const bots = s.bots ?? [];
  if (!bots.length) {
    return <p className="hint">No bots yet. Test a strategy below, then run it as a paper bot.</p>;
  }
  return (
    <ul className="plain-list">
      {bots.map((b) => (
        <li key={b.id} className="bot">
          <div className="watch-head">
            <strong>{b.strategy_title}</strong>
            <span className="sub-inline">
              {b.symbol}, {b.timeframe} candles
            </span>
            <span className={`pill ${b.enabled ? "v-safe" : ""}`}>{b.enabled ? "Running" : "Paused"}</span>
            <button className="link-button small" onClick={() => void api3.toggleBot(b.id, !b.enabled).then(onChange)}>
              {b.enabled ? "Pause" : "Resume"}
            </button>
            <button className="link-button small" onClick={() => void api3.removeBot(b.id).then(onChange)}>
              Remove
            </button>
          </div>
          {b.last_note && <p className="sub">{b.last_note}</p>}
        </li>
      ))}
    </ul>
  );
}

const LIMIT_FIELDS: { key: keyof RiskLimits; label: string; min: number; max: number; step: number; unit: string }[] = [
  { key: "risk_per_trade_pct", label: "Most one trade may lose", min: 0.1, max: 1, step: 0.1, unit: "% of account" },
  { key: "max_position_pct", label: "Most in one coin", min: 1, max: 50, step: 1, unit: "% of account" },
  { key: "max_total_exposure_pct", label: "Most in coins overall", min: 1, max: 100, step: 1, unit: "% of account" },
  { key: "max_open_positions", label: "Open positions", min: 1, max: 10, step: 1, unit: "at most" },
  { key: "daily_loss_stop_pct", label: "Daily loss stop", min: 0.5, max: 10, step: 0.5, unit: "% in a day" },
  { key: "max_drawdown_pct", label: "Drawdown stop", min: 2, max: 50, step: 1, unit: "% below peak" },
];

function Limits({ limits, onSaved }: { limits: RiskLimits; onSaved: () => void }) {
  const [v, setV] = useState(limits);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <details className="panel limits">
      <summary>Risk limits</summary>
      <p className="hint">
        Fixed rules that approve, shrink or refuse every order. The ranges are capped so the limits stay protective.
      </p>
      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          api3.setLimits(v).then(() => {
            setMsg("Saved.");
            onSaved();
          }, (err: Error) => setMsg(err.message));
        }}
      >
        {LIMIT_FIELDS.map((f) => (
          <label key={f.key} className="field">
            <span>{f.label}</span>
            <input
              type="number"
              min={f.min}
              max={f.max}
              step={f.step}
              value={v[f.key]}
              onChange={(e) => setV({ ...v, [f.key]: Number(e.target.value) })}
            />
            <span className="hint">
              {f.unit}, {f.min} to {f.max}
            </span>
          </label>
        ))}
        <div className="form-actions">
          <button className="secondary" type="submit">
            Save limits
          </button>
          {msg && <span className="hint">{msg}</span>}
        </div>
      </form>
    </details>
  );
}

function Trades({ s }: { s: PaperStatus }) {
  const rows = s.trades ?? [];
  if (!rows.length) return <p className="empty">No paper trades yet.</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Trade</th>
            <th scope="col" className="num">Price</th>
            <th scope="col" className="num">Fee</th>
            <th scope="col" className="num">Profit</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id}>
              <td className="nowrap">{when(t.ts)}</td>
              <td>
                <span className="mono">
                  {t.side === "buy" ? "Bought" : "Sold"} {amount(t.amount)} {t.symbol}
                </span>
                <span className="sub">{t.reason}</span>
              </td>
              <td className="num mono">
                {price(t.price)}
                <span className="sub nowrap">{t.slippage_bps.toFixed(1)} bps, {t.liquidity}</span>
              </td>
              <td className="num mono">{money(t.fee, s.quote)}</td>
              <td className={`num mono ${t.pnl !== null && t.pnl < 0 ? "down" : ""}`}>{t.pnl === null ? "" : money(t.pnl, s.quote)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LiveGate({ s }: { s: PaperStatus }) {
  if (!s.gate) return null;
  return (
    <div className="panel gate">
      <div className="ticket-head">
        <h2>Live trading</h2>
        <span className="pill">Locked</span>
      </div>
      <ul className="checks">
        {s.gate.checks.map((c) => (
          <li key={c.label} className={c.done ? "ran" : "skipped"}>
            <span aria-hidden="true">{c.done ? "✓" : "○"}</span>
            <span>
              {c.label}
              <span className="sub">{c.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function PaperView() {
  const [s, setS] = useState<PaperStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resetting, setResetting] = useState(false);

  const load = useCallback(() => {
    api3.paper().then(
      (x) => {
        setS(x);
        setError(null);
      },
      (e: Error) => setError(e.message),
    );
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, REFRESH_MS);
    return () => clearInterval(t);
  }, [load]);

  return (
    <section aria-labelledby="paper-title">
      <div className="title-row">
        <h1 id="paper-title">Paper Desk</h1>
        <span className="pill">Simulated</span>
      </div>
      <p className="lede">
        Practise trading with paper money against live prices. Fills include fees and slippage from the real order book,
        and fixed risk rules check every order. No real money moves, ever.
      </p>
      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}
      {s && !s.accepted && <DisclosureCard onAccepted={load} />}
      {s && s.accepted && !s.started && <StartForm venues={s.venues} onStarted={load} />}
      {s && s.accepted && s.started && (
        <>
          <p className="meta">
            Prices from {s.venue_name}. Paper account opened {s.started_at ? new Date(s.started_at).toLocaleDateString("en-AU") : ""}{" "}
            with {money(s.starting_cash, s.quote)}.
          </p>
          <Stats s={s} />
          {s.halted && <p className="warn">{s.halted}</p>}
          <EquityChart points={s.equity_curve ?? []} baseline={s.starting_cash ?? 0} quote={s.quote ?? "AUD"} label="Paper account value" />

          <h2 className="section-title">Positions</h2>
          <Positions s={s} onChange={load} />

          <OrderTicket s={s} onDone={load} />

          <h2 className="section-title">Bots</h2>
          <Bots s={s} onChange={load} />
          <Backtest s={s} onBot={load} />

          {s.limits && <Limits limits={s.limits} onSaved={load} />}

          <h2 className="section-title">Recent paper trades</h2>
          <Trades s={s} />

          <LiveGate s={s} />

          <div className="reset">
            {resetting ? (
              <StartForm venues={s.venues} onStarted={() => { setResetting(false); load(); }} restart />
            ) : (
              <button className="link-button small" onClick={() => setResetting(true)}>
                Start the paper account over
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
