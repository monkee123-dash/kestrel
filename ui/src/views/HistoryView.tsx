import { useEffect, useState } from "react";
import { api, type HistoryRow, type Report } from "../api";

const VERDICT = { danger: "Don't sign", caution: "Read first", safe: "No warnings", unknown: "Couldn't check" } as const;
const KIND = { url: "Link", address: "Address", source: "Source", request: "Signing request" } as const;

function when(iso: string) {
  const d = new Date(iso);
  return d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function HistoryView({ onOpen }: { onOpen: (r: Report) => void }) {
  const [rows, setRows] = useState<HistoryRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .history()
      .then(setRows)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <section aria-labelledby="history-title">
      <h1 id="history-title">History</h1>
      <p className="lede">Your past checks. They're stored only on this computer.</p>

      {error && (
        <div className="banner" role="alert">
          {error}
        </div>
      )}
      {rows && rows.length === 0 && <p className="empty">No checks yet. Run one from the Check tab.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table className="history">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">What</th>
                <th scope="col">Result</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="nowrap">{when(r.created_at)}</td>
                  <td>
                    <button
                      className="row-link"
                      onClick={() => {
                        void api
                          .historyItem(r.id)
                          .then(onOpen)
                          .catch((e: Error) => setError(e.message));
                      }}
                    >
                      <span className="sub">{KIND[r.kind]}</span>
                      <span className="mono truncate">{r.target}</span>
                    </button>
                  </td>
                  <td>
                    <span className={`pill v-${r.verdict}`}>{VERDICT[r.verdict]}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
