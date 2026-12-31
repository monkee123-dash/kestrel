import { useEffect, useRef, useState } from "react";
import { api, type Health, type Report } from "../api";
import { ChainSelect } from "../components/ChainSelect";
import { CheckBox, useCheckBox } from "../components/CheckBox";
import { ReportPanel } from "../components/ReportPanel";

interface Props {
  health: Health | null;
  initial: Report | null;
  onConsumeInitial: () => void;
  prefill?: string | null;
  onConsumePrefill?: () => void;
  onOpenApprovals: () => void;
}

const DRAINER_PERMIT = JSON.stringify(
  {
    primaryType: "Permit",
    domain: { name: "USD Coin", chainId: 1, verifyingContract: "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48" },
    message: {
      spender: "0x9999999999999999999999999999999999999999",
      value: "115792089237316195423570985008687907853269984665640564039457584007913129639935",
      deadline: "115792089237316195423570985008687907853269984665640564039457584007913129639935",
    },
  },
  null,
  2,
);

const EXAMPLES = [
  { label: "A fake claim link", value: "uniswap-airdrop-claim.com" },
  { label: "A signature that drains a wallet", value: DRAINER_PERMIT },
  { label: "A real site", value: "app.uniswap.org" },
];

export function CheckView({ health, initial, onConsumeInitial, prefill, onConsumePrefill, onOpenApprovals }: Props) {
  const { value: target, setValue: setTarget, kind } = useCheckBox();
  const [chain, setChain] = useState("1");
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const resultRef = useRef<HTMLDivElement>(null);
  const latest = useRef(0);

  useEffect(() => {
    if (health) setChain(health.default_chain);
  }, [health]);

  useEffect(() => {
    if (initial) {
      setReport(initial);
      setTarget(initial.kind === "url" || initial.kind === "address" ? initial.target : "");
      if (initial.chain_id && initial.kind === "address" && initial.chain_id !== "solana") setChain(initial.chain_id);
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

  async function run(value = target) {
    if (!value.trim()) return;
    const mine = ++latest.current;
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      const r = await api.check(value, chain);
      if (mine !== latest.current) return; // a newer check has started
      setReport(r);
      requestAnimationFrame(() => resultRef.current?.focus());
    } catch (e) {
      if (mine === latest.current) setError((e as Error).message);
    } finally {
      if (mine === latest.current) setBusy(false);
    }
  }

  return (
    <section aria-labelledby="check-title">
      <h1 id="check-title">Check before you sign</h1>
      <p className="lede">Kestrel tells you in plain English what it found, where it came from and what it couldn't check.</p>

      <CheckBox value={target} onChange={setTarget} onCheck={() => void run()} busy={busy}>
        {kind === "address" && <ChainSelect id="chain" value={chain} onChange={setChain} chains={health?.chains} />}
      </CheckBox>

      {!report && !error && !busy && (
        <>
          <div className="try">
            <span>Try it:</span>
            {EXAMPLES.map((ex) => (
              <button
                key={ex.label}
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
          <dl className="pasteable">
            <div>
              <dt>A link</dt>
              <dd>From a DM, an email or a post, before you open it.</dd>
            </div>
            <div>
              <dt>A token, contract or wallet address</dt>
              <dd>0x addresses on ten networks, and Solana tokens.</dd>
            </div>
            <div>
              <dt>A signing request</dt>
              <dd>
                When your wallet pops up, copy the message or the data it shows and paste it here before you confirm.
                Kestrel reads it on this computer and says what it would do.
              </dd>
            </div>
            <div>
              <dt>Contract source</dt>
              <dd>Solidity code, scanned for known drainer patterns.</dd>
            </div>
          </dl>
        </>
      )}

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}

      <div ref={resultRef} tabIndex={-1} className="result-anchor">
        {report && <ReportPanel report={report} onOpenApprovals={onOpenApprovals} />}
      </div>
    </section>
  );
}
