import { useEffect, useRef, useState } from "react";
import { api, type Health, type Report } from "../api";
import { ChainSelect } from "../components/ChainSelect";
import { ReportPanel } from "../components/ReportPanel";

interface Props {
  health: Health | null;
  initial: Report | null;
  onConsumeInitial: () => void;
  prefill?: string | null;
  onConsumePrefill?: () => void;
}

const EXAMPLES = [
  { label: "A fake claim link", value: "uniswap-airdrop-claim.com" },
  { label: "A real site", value: "app.uniswap.org" },
];

function guessKind(text: string): string | null {
  const t = text.trim();
  if (!t) return null;
  if (/^0x[0-9a-fA-F]{40}$/.test(t)) return "Address";
  if (/pragma\s+solidity|\bcontract\s+\w+/.test(t)) return "Contract source";
  if (!/\s/.test(t) && t.includes(".")) return "Link";
  return null;
}

export function CheckView({ health, initial, onConsumeInitial, prefill, onConsumePrefill }: Props) {
  const [target, setTarget] = useState("");
  const [chain, setChain] = useState("1");
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const resultRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (health) setChain(health.default_chain);
  }, [health]);

  useEffect(() => {
    if (initial) {
      setReport(initial);
      setTarget(initial.kind === "source" ? "" : initial.target);
      if (initial.chain_id) setChain(initial.chain_id);
      onConsumeInitial();
    }
  }, [initial, onConsumeInitial]);

  useEffect(() => {
    if (prefill) {
      setTarget(prefill);
      void run(prefill);
      onConsumePrefill?.();
    }
  }, [prefill]);

  const kind = guessKind(target);

  async function run(value = target) {
    if (!value.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.check(value, chain);
      setReport(r);
      requestAnimationFrame(() => resultRef.current?.focus());
    } catch (e) {
      setError((e as Error).message);
      setReport(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="check-title">
      <h1 id="check-title">Check before you sign</h1>
      <p className="lede">
        Paste a link, a token or contract address, or contract source code. Kestrel checks it against scam
        databases and known drainer patterns, then tells you what it found in plain English.
      </p>

      <form
        className="intake"
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <label htmlFor="target" className="visually-hidden">
          Link, address or contract source
        </label>
        <textarea
          id="target"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void run();
            if (e.key === "Enter" && !e.shiftKey && !target.includes("\n") && kind !== "Contract source") {
              e.preventDefault();
              void run();
            }
          }}
          placeholder="https://… or 0x… or pragma solidity …"
          rows={target.includes("\n") ? 10 : 2}
          spellCheck={false}
          autoComplete="off"
        />
        <div className="intake-bar">
          <span className="intake-kind" aria-live="polite">
            {kind ? `Looks like: ${kind.toLowerCase()}` : ""}
          </span>
          {kind === "Address" && (
            <ChainSelect id="chain" value={chain} onChange={setChain} chains={health?.chains} />
          )}
          <button className="primary" type="submit" disabled={busy || !target.trim()}>
            {busy ? "Checking…" : "Check"}
          </button>
        </div>
      </form>

      {!report && !error && !busy && (
        <div className="try">
          <span>Try it:</span>
          {EXAMPLES.map((ex) => (
            <button
              key={ex.value}
              className="link-button"
              onClick={() => {
                setTarget(ex.value);
                void run(ex.value);
              }}
            >
              {ex.label}
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      <div ref={resultRef} tabIndex={-1} className="result-anchor">
        {report && <ReportPanel report={report} />}
      </div>
    </section>
  );
}
