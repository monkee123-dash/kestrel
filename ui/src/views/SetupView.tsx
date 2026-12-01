import { useState } from "react";
import { api, type Health } from "../api";
import { ProfileEditor } from "../components/ProfileEditor";
import { ProPanel } from "../components/ProPanel";

function KeyRow({ name, set, what, url }: { name: string; set: boolean; what: string; url: string }) {
  return (
    <li className="key-row">
      <div>
        <h3>
          {name} <span className={`pill ${set ? "v-safe" : "v-unknown"}`}>{set ? "Added" : "Not added"}</span>
        </h3>
        <p>{what}</p>
        {!set && (
          <p className="hint">
            Get a free key at{" "}
            <a href={url} target="_blank" rel="noreferrer noopener">
              {new URL(url).hostname}
            </a>
            , then run <code>kestrel keys set {name.toLowerCase()}</code> in a terminal.
          </p>
        )}
      </div>
    </li>
  );
}

export function SetupView({ health }: { health: Health | null }) {
  const [cleared, setCleared] = useState(false);

  return (
    <section aria-labelledby="setup-title">
      <h1 id="setup-title">Setup</h1>
      <p className="lede">
        Kestrel works without any keys. Adding free API keys turns on extra checks. Keys are saved in your
        computer's keychain, never in a file and never sent to Kestrel.
      </p>

      <h2 className="section-title">Your profile</h2>
      <ProfileEditor />

      <h2 className="section-title">Kestrel Pro</h2>
      <ProPanel />

      <h2 className="section-title">Optional keys</h2>
      <ul className="keys">
        <KeyRow
          name="Etherscan"
          set={!!health?.keys.etherscan}
          what="Reads a contract's verified source code so Kestrel can scan it for drainer patterns."
          url="https://etherscan.io/myapikey"
        />
        <KeyRow
          name="GoPlus"
          set={!!health?.keys.goplus}
          what="Raises GoPlus rate limits. The free public tier works without one."
          url="https://gopluslabs.io/"
        />
        <KeyRow
          name="GitHub"
          set={!!health?.keys.github}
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
      <button
        className="secondary"
        onClick={() => {
          void api.clearHistory().then(() => setCleared(true));
        }}
      >
        {cleared ? "History cleared" : "Clear history"}
      </button>

      <h2 className="section-title">Use Kestrel from Claude</h2>
      <p>
        Add Kestrel as a tool in Claude Desktop or Claude Code and ask things like “is this claim link safe?”.
        Run <code>kestrel mcp</code> as the server command. The tools are read-only: they can't sign or send
        anything.
      </p>
    </section>
  );
}
