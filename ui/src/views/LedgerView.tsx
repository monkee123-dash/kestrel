import { useCallback, useEffect, useState } from "react";
import { api3, type LedgerData, type LedgerEntry, type LedgerEntryInput, type YearReport } from "../api";
import { amount, day, money } from "../format";

export type LedgerPrefill = Partial<LedgerEntryInput>;

const today = () => new Date().toLocaleDateString("en-CA"); // YYYY-MM-DD in local time

const BLANK: LedgerEntryInput = {
  kind: "income",
  date: today(),
  asset: "",
  amount: 0,
  aud_value: 0,
  fee_aud: 0,
  category: "bounty",
  to_asset: "",
  to_amount: null,
  for_services: false,
  wallet: "",
  tx_hash: "",
  reason: "",
  counterparty: "",
  link: "",
  notes: "",
};

const VALUE_LABEL: Record<string, string> = {
  income: "Value when received (AUD)",
  airdrop: "Value when received (AUD)",
  buy: "Amount paid (AUD)",
  sell: "Amount received (AUD)",
  swap: "Value of what you received (AUD)",
};

function EntryForm({
  data,
  initial,
  editing,
  onSaved,
  onCancel,
}: {
  data: LedgerData;
  initial: LedgerEntryInput;
  editing: number | null;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [e, setE] = useState<LedgerEntryInput>(initial);
  const [error, setError] = useState<string | null>(null);
  const [priceNote, setPriceNote] = useState<string | null>(null);
  const set = <K extends keyof LedgerEntryInput>(k: K, v: LedgerEntryInput[K]) => setE((cur) => ({ ...cur, [k]: v }));

  useEffect(() => setE(initial), [initial]);

  const lookUp = () => {
    setPriceNote("Looking up…");
    api3.price(e.asset, e.date).then(
      (p) => {
        set("aud_value", Math.round(p.price * e.amount * 100) / 100);
        setPriceNote(`A$${p.price.toLocaleString("en-AU")} per ${e.asset.toUpperCase()} from ${p.source}.`);
      },
      (err: Error) => setPriceNote(err.message),
    );
  };

  return (
    <form
      className="panel"
      onSubmit={(ev) => {
        ev.preventDefault();
        setError(null);
        const save = editing ? api3.updateEntry(editing, e) : api3.addEntry(e);
        save.then(onSaved, (err: Error) => setError(err.message));
      }}
    >
      <h2>{editing ? "Edit entry" : "Add an entry"}</h2>
      <div className="form-grid">
        <label className="field">
          <span>What happened</span>
          <select value={e.kind} onChange={(ev) => set("kind", ev.target.value as LedgerEntryInput["kind"])}>
            {Object.entries(data.kinds).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {e.kind === "income" && (
          <label className="field">
            <span>Paid for</span>
            <select value={e.category} onChange={(ev) => set("category", ev.target.value)}>
              {Object.entries(data.categories).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="field">
          <span>Date</span>
          <input type="date" required value={e.date} max={today()} onChange={(ev) => set("date", ev.target.value)} />
        </label>
        <label className="field">
          <span>{e.kind === "sell" || e.kind === "swap" ? "Coin given up" : "Coin"}</span>
          <input required placeholder="USDC" value={e.asset} onChange={(ev) => set("asset", ev.target.value.toUpperCase())} />
        </label>
        <label className="field">
          <span>Amount</span>
          <input type="number" step="any" min={0} required value={e.amount || ""} onChange={(ev) => set("amount", Number(ev.target.value))} />
        </label>
        <label className="field">
          <span>{VALUE_LABEL[e.kind]}</span>
          <input type="number" step="0.01" min={0} required value={e.aud_value || ""} onChange={(ev) => set("aud_value", Number(ev.target.value))} />
          <span className="hint">
            {e.asset && e.amount > 0 ? (
              <button type="button" className="link-button small" onClick={lookUp}>
                Look up the AUD price for that day
              </button>
            ) : (
              "Market value in Australian dollars at the time."
            )}
          </span>
          {priceNote && <span className="hint">{priceNote}</span>}
        </label>
        {e.kind === "swap" && (
          <>
            <label className="field">
              <span>Coin received</span>
              <input required value={e.to_asset} onChange={(ev) => set("to_asset", ev.target.value.toUpperCase())} />
            </label>
            <label className="field">
              <span>Amount received</span>
              <input type="number" step="any" min={0} required value={e.to_amount ?? ""} onChange={(ev) => set("to_amount", Number(ev.target.value))} />
            </label>
          </>
        )}
        {(e.kind === "buy" || e.kind === "sell" || e.kind === "swap") && (
          <label className="field">
            <span>Fees (AUD)</span>
            <input type="number" step="0.01" min={0} value={e.fee_aud || ""} onChange={(ev) => set("fee_aud", Number(ev.target.value))} />
          </label>
        )}
        <label className="field wide">
          <span>Reason</span>
          <input placeholder="e.g. Superteam bounty: write a docs guide" value={e.reason} onChange={(ev) => set("reason", ev.target.value)} />
        </label>
        <label className="field">
          <span>From</span>
          <input placeholder="Sponsor, exchange or protocol" value={e.counterparty} onChange={(ev) => set("counterparty", ev.target.value)} />
        </label>
        <label className="field">
          <span>Wallet</span>
          <input placeholder="Public address or exchange account" value={e.wallet} onChange={(ev) => set("wallet", ev.target.value)} />
        </label>
        <label className="field">
          <span>Transaction hash</span>
          <input className="mono" value={e.tx_hash} onChange={(ev) => set("tx_hash", ev.target.value.trim())} />
        </label>
        <label className="field">
          <span>Link</span>
          <input type="url" value={e.link} onChange={(ev) => set("link", ev.target.value)} />
        </label>
        {e.kind === "airdrop" && (
          <label className="check-field wide">
            <input type="checkbox" checked={!!e.for_services} onChange={(ev) => set("for_services", ev.target.checked)} />
            <span>I got this airdrop in return for work or services (it's then counted as income)</span>
          </label>
        )}
      </div>
      {error && <p className="warn">{error}</p>}
      <div className="form-actions">
        <button className="primary" type="submit">
          {editing ? "Save changes" : "Add to ledger"}
        </button>
        <button className="secondary" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Report({ fy, onClose }: { fy: number; onClose: () => void }) {
  const [r, setR] = useState<YearReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api3.report(fy).then(setR, (e: Error) => setError(e.message));
  }, [fy]);
  if (error) return <p className="warn">{error}</p>;
  if (!r) return null;
  const rows: [string, number][] = [
    ["Crypto income", r.income_total],
    ["Gains on coins held over 12 months, before the discount", r.gains_discountable],
    ["Other capital gains", r.gains_other],
    ["Capital losses this year", -r.losses],
    ["Losses brought forward", -r.losses_brought_forward],
    ["Net capital gain", r.net_capital_gain],
    ["Losses carried forward", r.losses_carried_forward],
  ];
  return (
    <div className="panel report-fy">
      <div className="ticket-head">
        <h2>Tax summary, FY {r.label}</h2>
        <button className="link-button small" onClick={onClose}>
          Close
        </button>
      </div>
      <div className="table-wrap">
        <table>
          <tbody>
            {rows.map(([k, v]) => (
              <tr key={k} className={k === "Net capital gain" ? "total" : ""}>
                <td>{k}</td>
                <td className="num mono">{money(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {r.disposals.length > 0 && (
        <>
          <h3 className="section-title">Disposals</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col">Coin</th>
                  <th scope="col" className="num">Proceeds</th>
                  <th scope="col" className="num">Cost base</th>
                  <th scope="col" className="num">Gain or loss</th>
                </tr>
              </thead>
              <tbody>
                {r.disposals.map((d) => (
                  <tr key={d.entry_id}>
                    <td className="nowrap">{day(d.date)}</td>
                    <td>
                      <span className="mono">
                        {amount(d.amount)} {d.asset}
                      </span>
                      {d.parcels.some((p) => p.discount_eligible) && <span className="sub">Held over 12 months</span>}
                    </td>
                    <td className="num mono">{money(d.proceeds)}</td>
                    <td className="num mono">{money(d.cost_base)}</td>
                    <td className={`num mono ${d.gain < 0 ? "down" : ""}`}>{money(d.gain)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {r.warnings.map((w) => (
        <p key={w} className="warn">
          {w}
        </p>
      ))}
      <p className="form-actions">
        <a className="secondary button-link" href={`/api/ledger-report/${r.fy}.csv`} download>
          Download for your tax agent (CSV)
        </a>
      </p>
    </div>
  );
}

function describe(e: LedgerEntry, data: LedgerData): string {
  if (e.kind === "income") return data.categories[e.category] ?? "Income";
  if (e.kind === "swap") return `Swapped for ${amount(e.to_amount ?? 0)} ${e.to_asset}`;
  return data.kinds[e.kind];
}

export function LedgerView({ prefill, onConsumePrefill }: { prefill: LedgerPrefill | null; onConsumePrefill: () => void }) {
  const [data, setData] = useState<LedgerData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<{ initial: LedgerEntryInput; editing: number | null } | null>(null);
  const [report, setReport] = useState<number | null>(null);

  const load = useCallback(() => {
    api3.ledger().then(setData, (e: Error) => setError(e.message));
  }, []);

  useEffect(load, [load]);

  useEffect(() => {
    if (prefill) {
      setForm({ initial: { ...BLANK, date: today(), ...prefill }, editing: null });
      onConsumePrefill();
    }
  }, [prefill, onConsumePrefill]);

  return (
    <section aria-labelledby="ledger-title">
      <div className="title-row">
        <h1 id="ledger-title">Ledger</h1>
        {!form && (
          <button className="primary" onClick={() => setForm({ initial: { ...BLANK, date: today() }, editing: null })}>
            Add an entry
          </button>
        )}
      </div>
      <p className="lede">
        A record of crypto you earn, receive, buy and sell, valued in Australian dollars, with what the ATO asks you to keep:
        the date, the value, why you received it, the wallet and the transaction.
      </p>
      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      {data && form && (
        <EntryForm
          data={data}
          initial={form.initial}
          editing={form.editing}
          onSaved={() => {
            setForm(null);
            load();
          }}
          onCancel={() => setForm(null)}
        />
      )}

      {data && data.years.length > 0 && (
        <>
          <h2 className="section-title">By financial year</h2>
          <ul className="years">
            {data.years.map((y) => (
              <li key={y.fy}>
                <div>
                  <strong>FY {y.label}</strong>
                  <span className="sub">
                    {money(y.income_total)} income, {y.disposals} sale{y.disposals === 1 ? "" : "s"} or swap
                    {y.disposals === 1 ? "" : "s"}
                  </span>
                </div>
                {data.pro ? (
                  <button className="secondary small" onClick={() => setReport(y.fy)}>
                    Tax summary
                  </button>
                ) : (
                  <span className="pill">Tax summary in Pro</span>
                )}
              </li>
            ))}
          </ul>
          {report !== null && <Report fy={report} onClose={() => setReport(null)} />}
          {data.years.flatMap((y) => y.warnings).map((w) => (
            <p key={w} className="warn">
              {w}
            </p>
          ))}
        </>
      )}

      {data && (
        <>
          <div className="block-head">
            <h2 className="section-title">Entries</h2>
            {data.entries.length > 0 && (
              <a href="/api/ledger-export.csv" download className="small">
                Export all entries (CSV)
              </a>
            )}
          </div>
          {data.entries.length === 0 ? (
            <p className="empty">
              Nothing logged yet. When a bounty pays out, use “Log a payment” on the Bounties tab, or add it here.
            </p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Date</th>
                    <th scope="col">Entry</th>
                    <th scope="col" className="num">AUD</th>
                    <th scope="col">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {data.entries.map((e) => (
                    <tr key={e.id}>
                      <td className="nowrap">{day(e.date)}</td>
                      <td>
                        <span className="mono">
                          {amount(e.amount)} {e.asset}
                        </span>{" "}
                        <span className="sub-inline">{describe(e, data)}</span>
                        {e.reason && <span className="sub">{e.reason}</span>}
                        {e.tx_hash && <span className="sub mono truncate">{e.tx_hash}</span>}
                      </td>
                      <td className="num mono">{money(e.aud_value)}</td>
                      <td className="actions nowrap">
                        <button
                          className="link-button small"
                          onClick={() => {
                            const { id: _id, created_at: _c, ...rest } = e;
                            setForm({ initial: rest, editing: e.id });
                            window.scrollTo({ top: 0, behavior: "smooth" });
                          }}
                        >
                          Edit
                        </button>{" "}
                        <button className="link-button small" onClick={() => void api3.deleteEntry(e.id).then(load)}>
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <label className="check-field business">
            <input
              type="checkbox"
              checked={data.business_trader}
              onChange={(ev) => void api3.setBusiness(ev.target.checked).then(load)}
            />
            <span>I trade crypto as a business (no 12-month discount)</span>
          </label>

          <ul className="fineprint notes-list">
            {data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
