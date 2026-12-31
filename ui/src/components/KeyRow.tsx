import { useState } from "react";
import { api, type KeyName } from "../api";

interface Props {
  id: KeyName;
  name: string;
  saved: boolean;
  what: string;
  url: string;
  onChange: () => void;
}

/** Add or remove one API key. The key goes straight to the system keychain and is never shown again. */
export function KeyRow({ id, name, saved, what, url, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function change(action: Promise<unknown>) {
    setError(null);
    try {
      await action;
      setValue("");
      setOpen(false);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <li className="key-row">
      <div className="key-head">
        <h3>
          {name} <span className={`pill ${saved ? "v-safe" : "v-unknown"}`}>{saved ? "Added" : "Not added"}</span>
        </h3>
        {saved ? (
          <button className="link-button small" onClick={() => void change(api.removeKey(id))}>
            Remove {name} key
          </button>
        ) : (
          <button className="secondary small" aria-expanded={open} onClick={() => setOpen(!open)}>
            Add key
          </button>
        )}
      </div>
      <p>{what}</p>
      {open && !saved && (
        <form
          className="key-form"
          onSubmit={(e) => {
            e.preventDefault();
            void change(api.saveKey(id, value));
          }}
        >
          <label className="field">
            <span>{name} API key</span>
            <input
              className="mono"
              type="password"
              autoComplete="off"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              autoFocus
            />
            <span className="hint">
              Get a free one at{" "}
              <a href={url} target="_blank" rel="noreferrer noopener">
                {new URL(url).hostname}
              </a>
              . It's an API key, never your wallet's private key.
            </span>
          </label>
          <button className="primary small" type="submit" disabled={value.trim().length < 8}>
            Save key
          </button>
        </form>
      )}
      {error && (
        <p className="warn" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}
