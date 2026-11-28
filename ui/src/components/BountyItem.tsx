import { useState } from "react";
import { api2, type Listing } from "../api";
import { closes } from "../format";

export function BountyItem({ item, compact = false }: { item: Listing; compact?: boolean }) {
  const [steps, setSteps] = useState<string[] | null>(null);
  const meta = [item.source, item.sponsor, closes(item.days_left)];
  if (item.submissions !== null) meta.push(`${item.submissions} entries`);

  return (
    <li className="bounty">
      <div className="bounty-head">
        <a href={item.url} target="_blank" rel="noreferrer noopener" className="bounty-title">
          {item.title}
        </a>
        <span className={item.reward_usd === null ? "reward reward-unknown" : "reward"}>{item.reward_text}</span>
      </div>
      <p className="meta">{meta.filter(Boolean).join(", ")}</p>
      {item.trust_warning && <p className="warn">{item.trust_warning}</p>}
      {!compact && (
        <>
          <ul className="reasons">
            {item.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          {steps === null ? (
            <button className="link-button small" onClick={() => void api2.checklist(item.kind).then(setSteps)}>
              How to enter
            </button>
          ) : (
            <ol className="steps">
              {steps.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
          )}
        </>
      )}
    </li>
  );
}
