import type { CheckStatus } from "../api";

export function SourceLine({ sources }: { sources: CheckStatus[] }) {
  return (
    <ul className="source-line" aria-label="Data sources">
      {sources.map((s) => (
        <li key={s.name} className={s.ran ? "ran" : "skipped"} title={s.note}>
          <span aria-hidden="true">{s.ran ? "✓" : "–"}</span> {s.name}
          <span className="note">{s.ran ? ` ${s.note}` : " unavailable"}</span>
        </li>
      ))}
    </ul>
  );
}
