import { useState } from "react";
import { api, type Health } from "../api";
import { KeyRow } from "../components/KeyRow";
import { ProfileEditor } from "../components/ProfileEditor";
import { ProPanel } from "../components/ProPanel";

export function SetupView({ health, onKeysChanged }: { health: Health | null; onKeysChanged: () => void }) {
  const [cleared, setCleared] = useState(false);
  const [confirming, setConfirming] = useState(false);

  return (
    <section aria-labelledby="setup-title">
      <h1 id="setup-title">Setup</h1>
      <p className="lede">
        Kestrel works without any keys. Adding free API keys turns on extra checks. Keys are saved in your
        computer's keychain and only sent to the service they belong to.
      </p>

      <h2 className="section-title">Your profile</h2>
      <ProfileEditor />

      <h2 className="section-title">Kestrel Pro</h2>
      <ProPanel />

      <h2 className="section-title">Optional keys</h2>
      <ul className="keys">
        <KeyRow
          id="etherscan"
          name="Etherscan"
          onChange={onKeysChanged}
          saved={!!health?.keys.etherscan}
          what="Reads a contract's verified source code so Kestrel can scan it for drainer patterns."
          url="https://etherscan.io/myapikey"
        />
        <KeyRow
          id="goplus"
          name="GoPlus"
          onChange={onKeysChanged}
          saved={!!health?.keys.goplus}
          what="Raises GoPlus rate limits. The free public tier works without one."
          url="https://gopluslabs.io/"
        />
        <KeyRow
          id="github"
          name="GitHub"
          onChange={onKeysChanged}
          saved={!!health?.keys.github}
          what="Raises GitHub's search limit for bounty issues. A token with no permissions is enough."
          url="https://github.com/settings/personal-access-tokens"
        />
      </ul>
      <p className="hint">
        To see Superteam Earn listings open to AI agents, run <code>kestrel superteam connect</code>. It registers an
        agent for you and saves its key. {health?.keys.superteam ? "Connected." : "Not connected."}
      </p>

      <h2 className="section-title">Your data</h2>
      <p>
        Your checks, paper trades and ledger live in one file on this computer. Nothing is uploaded. Clearing check
        history can't be undone; it doesn't touch the ledger.
      </p>
      {cleared ? (
        <p role="status">Check history cleared.</p>
      ) : confirming ? (
        <div className="form-actions">
          <button
            className="secondary danger"
            onClick={() => {
              void api.clearHistory().then(() => setCleared(true));
            }}
          >
            Yes, clear my check history
          </button>
          <button className="link-button" onClick={() => setConfirming(false)}>
            Keep it
          </button>
        </div>
      ) : (
        <button className="secondary" onClick={() => setConfirming(true)}>
          Clear check history
        </button>
      )}

      <h2 className="section-title">Use Kestrel from Claude</h2>
      <p>
        Add Kestrel as a tool in Claude Desktop or Claude Code and ask things like “is this claim link safe?”.
        Run <code>kestrel mcp</code> as the server command. The tools are read-only: they can't sign or send
        anything.
      </p>
    </section>
  );
}
