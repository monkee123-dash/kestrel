import type { Finding, Report, Severity, Verdict } from "../api";

const HEADLINE: Record<Verdict, string> = {
  danger: "Don't sign",
  caution: "Read before signing",
  safe: "No warnings found",
  unknown: "Couldn't check",
};

const KIND_LABEL = { url: "Link", address: "Address", source: "Contract source" } as const;

const GLYPH: Record<Severity, string> = { danger: "✕", caution: "!", info: "i" };
const SEVERITY_LABEL: Record<Severity, string> = { danger: "Danger", caution: "Caution", info: "Note" };

function FindingItem({ f }: { f: Finding }) {
  return (
    <li className={`finding sev-${f.severity}`}>
      <span className="glyph" aria-label={SEVERITY_LABEL[f.severity]}>
        {GLYPH[f.severity]}
      </span>
      <div>
        <h3>{f.title}</h3>
        <p>{f.detail}</p>
        <p className="source">Source: {f.source}</p>
      </div>
    </li>
  );
}

export function ReportPanel({ report }: { report: Report }) {
  const findings = [...report.findings].sort(
    (a, b) => rank(b.severity) - rank(a.severity),
  );
  const ran = report.checks.filter((c) => c.ran).length;

  return (
    <article className={`report v-${report.verdict}`} aria-labelledby="verdict">
      <header className="verdict">
        <h2 id="verdict">{HEADLINE[report.verdict]}</h2>
        <p className="summary">{report.summary}</p>
        <p className="specimen">
          <span className="specimen-kind">{KIND_LABEL[report.kind]}</span>
          <code>{report.target}</code>
        </p>
      </header>

      {Object.keys(report.facts).length > 0 && (
        <dl className="facts">
          {Object.entries(report.facts).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd className={v.startsWith("0x") ? "mono" : undefined}>{v}</dd>
            </div>
          ))}
        </dl>
      )}

      {findings.length > 0 && (
        <section>
          <h3 className="section-title">
            What Kestrel found ({findings.length})
          </h3>
          <ul className="findings">
            {findings.map((f) => (
              <FindingItem key={f.code} f={f} />
            ))}
          </ul>
        </section>
      )}

      <section>
        <h3 className="section-title">
          Checks that ran ({ran} of {report.checks.length})
        </h3>
        <ul className="checks">
          {report.checks.map((c) => (
            <li key={c.name} className={c.ran ? "ran" : "skipped"}>
              <span aria-hidden="true">{c.ran ? "✓" : "–"}</span>
              <span>
                {c.name}
                {c.note && <span className="note"> {c.note}</span>}
                {!c.ran && <span className="visually-hidden"> (didn't run)</span>}
              </span>
            </li>
          ))}
        </ul>
        {report.verdict === "safe" && (
          <p className="fineprint">
            No warnings isn't a guarantee. New scams appear every day, so still check the address bar and what
            your wallet asks you to sign.
          </p>
        )}
      </section>
    </article>
  );
}

function rank(s: Severity) {
  return s === "danger" ? 2 : s === "caution" ? 1 : 0;
}
