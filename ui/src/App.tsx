import { useCallback, useEffect, useState } from "react";
import { api, type Health, type Report } from "./api";
import { CheckView } from "./views/CheckView";
import { ApprovalsView } from "./views/ApprovalsView";
import { HistoryView } from "./views/HistoryView";
import { SetupView } from "./views/SetupView";
import { TodayView } from "./views/TodayView";
import { BountiesView } from "./views/BountiesView";
import { AirdropsView } from "./views/AirdropsView";
import { PaperView } from "./views/PaperView";
import { LedgerView, type LedgerPrefill } from "./views/LedgerView";

type Tab = "today" | "check" | "bounties" | "airdrops" | "paper" | "ledger" | "approvals" | "history" | "setup";

const TABS: { id: Tab; label: string }[] = [
  { id: "today", label: "This week" },
  { id: "check", label: "Check" },
  { id: "bounties", label: "Bounties" },
  { id: "airdrops", label: "Airdrops" },
  { id: "paper", label: "Paper Desk" },
  { id: "ledger", label: "Ledger" },
  { id: "approvals", label: "Approvals" },
  { id: "history", label: "History" },
  { id: "setup", label: "Setup" },
];

function Mark() {
  return (
    <svg className="mark" viewBox="0 0 32 32" aria-hidden="true">
      <path d="M3 18c5-1 8.5-4.5 13-10 4.5 5.5 8 9 13 10-5 0-8.5 1.5-13 7-4.5-5.5-8-7-13-7z" />
    </svg>
  );
}

export function App() {
  const [tab, setTab] = useState<Tab>(() => {
    const hash = window.location.hash.slice(1) as Tab;
    return TABS.some((t) => t.id === hash) ? hash : "today";
  });
  const [health, setHealth] = useState<Health | null>(null);
  const [engineError, setEngineError] = useState<string | null>(null);
  const [reopened, setReopened] = useState<Report | null>(null);
  const [prefill, setPrefill] = useState<string | null>(null);
  const [ledgerPrefill, setLedgerPrefill] = useState<LedgerPrefill | null>(null);
  const consumeLedgerPrefill = useCallback(() => setLedgerPrefill(null), []);

  useEffect(() => {
    const onHash = () => {
      const hash = window.location.hash.slice(1) as Tab;
      if (TABS.some((t) => t.id === hash)) setTab(hash);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch((e: Error) => setEngineError(e.message));
  }, []);

  const go = (next: Tab) => {
    setTab(next);
    window.history.replaceState(null, "", `#${next}`);
  };

  return (
    <div className="shell">
      <header className="rail">
        <div className="brand">
          <Mark />
          <span>Kestrel</span>
        </div>
        <nav aria-label="Main">
          {TABS.map((t) => (
            <button
              key={t.id}
              className="nav-item"
              aria-current={tab === t.id ? "page" : undefined}
              onClick={() => go(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <p className="rail-note">
          Kestrel never needs your seed phrase or private key. Anything that asks for one is a scam.
        </p>
        {health && <p className="rail-version">Version {health.version}</p>}
      </header>

      <main className="main">
        {engineError && (
          <div className="banner" role="alert">
            {engineError}
          </div>
        )}
        {tab === "today" && <TodayView go={go} />}
        {tab === "check" && (
          <CheckView
            health={health}
            initial={reopened}
            onConsumeInitial={() => setReopened(null)}
            prefill={prefill}
            onConsumePrefill={() => setPrefill(null)}
          />
        )}
        {tab === "bounties" && (
          <BountiesView
            onLog={(item) => {
              setLedgerPrefill({
                kind: "income",
                category: item.kind === "project" ? "freelance" : "bounty",
                reason: `${item.source}: ${item.title}`.slice(0, 300),
                counterparty: item.sponsor,
                link: item.url,
              });
              go("ledger");
            }}
          />
        )}
        {tab === "airdrops" && (
          <AirdropsView
            onCheck={(url) => {
              setPrefill(url);
              go("check");
            }}
            onLog={(row) => {
              setLedgerPrefill({ kind: "airdrop", reason: `Airdrop from ${row.name}`, counterparty: row.name, link: row.url });
              go("ledger");
            }}
          />
        )}
        {tab === "paper" && <PaperView />}
        {tab === "ledger" && <LedgerView prefill={ledgerPrefill} onConsumePrefill={consumeLedgerPrefill} />}
        {tab === "approvals" && <ApprovalsView health={health} />}
        {tab === "history" && (
          <HistoryView
            onOpen={(r) => {
              setReopened(r);
              go("check");
            }}
          />
        )}
        {tab === "setup" && <SetupView health={health} />}
      </main>
    </div>
  );
}
