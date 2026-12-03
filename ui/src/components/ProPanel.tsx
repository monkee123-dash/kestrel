import { useEffect, useState } from "react";
import { api3, type ProStatus } from "../api";

export function ProPanel() {
  const [s, setS] = useState<ProStatus | null>(null);
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api3.pro().then(setS);
  }, []);
  if (!s) return null;

  return (
    <div className="pro">
      <p>
        <span className={`pill ${s.pro ? "v-safe" : ""}`}>{s.pro ? "Pro" : "Free"}</span> {s.message}
      </p>
      <ul className="plain-list">
        {s.features.map((f) => (
          <li key={f.title}>
            <strong>{f.title}</strong> {!f.available && <span className="pill">Planned</span>}
            <span className="sub">{f.detail}</span>
          </li>
        ))}
      </ul>
      {s.pro ? (
        <button className="link-button small" onClick={() => void api3.removePro().then(setS)}>
          Remove the licence from this computer
        </button>
      ) : (
        <form
          className="field"
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            api3.activatePro(key).then(
              (x) => {
                setS(x);
                setKey("");
              },
              (err: Error) => setError(err.message),
            );
          }}
        >
          <span>Licence key</span>
          <textarea
            className="notes mono"
            rows={2}
            value={key}
            placeholder="KESTREL-PRO-…"
            onChange={(e) => setKey(e.target.value)}
          />
          {error && <span className="warn">{error}</span>}
          <span className="form-actions">
            <button className="secondary" type="submit" disabled={key.trim().length < 10}>
              Activate
            </button>
            {s.buy_url ? (
              <a href={s.buy_url} target="_blank" rel="noreferrer noopener">
                Buy Kestrel Pro
              </a>
            ) : (
              <span className="hint">Pro goes on sale at launch.</span>
            )}
          </span>
          <span className="hint">The key is checked on this computer. Nothing is sent anywhere.</span>
        </form>
      )}
    </div>
  );
}
