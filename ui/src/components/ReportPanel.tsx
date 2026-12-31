import type { Finding, Report, Severity, Verdict } from "../api";

const HEADLINE: Record<Verdict, string> = {
  danger: "Don't sign",
  caution: "Read before signing",
  safe: "No warnings found",
  unknown: "Couldn't check",
};

const KIND_LABEL = { url: "Link", address: "Address", source: "Contract source", request: "Signing request" } as const;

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

function NextSteps({ report, onOpenApprovals }: { report: Report; onOpenApprovals?: () => void }) {
  if (report.verdict !== "danger") return null;
  return (
    <section className="next-steps">
      <h3 className="section-title">What to do now</h3>
      <ol>
        <li>{report.kind === "request" ? "Reject the request in your wallet, then close the page that asked." : "Don't connect a wallet or sign anything. Close the page."}</li>
        <li>
          Already signed or approved something?{" "}
          {onOpenApprovals ? (
            <button className="link-button" onClick={onOpenApprovals}>
              Check your approvals
            </button>
          ) : (
            "Check your approvals"
          )}{" "}
          and revoke any you don't recognise.
        </li>
        <li>If you typed your recovery phrase anywhere, move what's left to a brand new wallet straight away. Revoking won't help.</li>
      </ol>
    </section>
  );
}

export function ReportPanel({ report, onOpenApprovals }: { report: Report; onOpenApprovals?: () => void }) {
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

      <NextSteps report={report} onOpenApprovals={onOpenApprovals} />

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
